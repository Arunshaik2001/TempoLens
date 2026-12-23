import datetime as dt
import hashlib
import json
import os
import subprocess
from pathlib import Path
import sys
import time
import winreg
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import Qt, QTimer, QUrl, QFileInfo, QLockFile
from PySide6.QtGui import QDesktopServices, QIcon, QPainter, QColor
from PySide6.QtWidgets import *
from tracker import Tracker, ROOT, HERE, sample, BROWSERS
from browser_activity import project
from grouping import aggregate_rows, mode_breakdown
from sync import SyncServer, local_address, private_write, vpn_ipv4
from sync_client import sync_once, parse_pairing
from extension_ids import store_url

assets = HERE if getattr(sys, "frozen", False) else HERE.parents[1] / "shared"
logo = assets / "icon.png" if assets == HERE else assets / "browser-extension/icon.png"
modes = ["Foreground only", "Background only", "Both", "Excluded"]


def duration(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02}m" if hours else f"{minutes}m {seconds:02}s"


def add(layout, widget, stretch=0):
    layout.addWidget(widget, stretch)
    return widget


def button(layout, name, action):
    b = add(layout, QPushButton(name))
    b.clicked.connect(lambda: action())
    return b


def row(layout):
    line = QHBoxLayout()
    layout.addLayout(line)
    return line


from controls import AmbientCanvas, Hours, Picker, Segments, Switch, animate, panel, text
import weekly
import psutil
from tracker import label
from PySide6.QtGui import QFont
from PySide6.QtCore import QFileSystemWatcher

PAGES = ["Today","Weekly insights","History","Applications","Browsers","Device sync","Settings"]
SUBS = ["Your activity at a glance.", "Activity by week.", "Explore your past activity.",
        "Choose how installed apps and websites contribute to reports.",
        "Connect the extension to collect website activity.", "Pair devices and manage connections.",
        "Control tracking and local data."]
THEMES = ["System","Light","Dark"]


def browser_path(ident):
    relative = {
        "chrome.exe": "Google/Chrome/Application",
        "brave.exe": "BraveSoftware/Brave-Browser/Application",
        "firefox.exe": "Mozilla Firefox",
    }[ident]
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + ident,
                                    0, winreg.KEY_READ | view) as key:
                    path = Path(os.path.expandvars(winreg.QueryValueEx(key, "")[0].strip('"')))
                    if path.is_absolute() and path.name.lower() == ident and path.is_file():
                        return path
            except OSError:
                continue
    for root in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        if os.environ.get(root):
            path = Path(os.environ[root]) / relative / ident
            if path.is_file():
                return path
    return None


def display_name(entry):
    def visible(value):
        return "".join(c for c in (value or "") if unicodedata.category(c) not in ("Cc","Cf")).strip()

    name = visible(entry.get("name"))
    if name:
        return name
    ident = visible(entry.get("id"))
    if entry.get("kind") == "site":
        return ident or "Unknown website"
    if ident.lower().endswith(".exe"):
        return label(ident.lower()).strip() or "Unknown app"
    return Path(ident).name.removesuffix(".desktop") or "Unknown app"


def installed():
    result = {}
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_32KEY,winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(hive,r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
                                    0,winreg.KEY_READ|view) as key:
                    for i in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            name = winreg.EnumKey(key,i).lower()
                            path = os.path.expandvars(winreg.QueryValue(key,name).strip('"'))
                            if name.endswith(".exe") and os.path.isfile(path):
                                result[name] = path
                        except OSError:
                            continue
            except OSError:
                continue
    return result


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TempoLens")
        self.resize(1080, 730)
        self.t = Tracker()
        self.s = self.t.state
        self.server = SyncServer(ROOT, lambda: self.t.snapshot(True))
        self.server.device_id = self.t.id
        self.pool = ThreadPoolExecutor(2)
        self.job = None
        self.pairfile = ROOT / "pair.json"
        self.pair = json.loads(self.pairfile.read_text()) if self.pairfile.exists() else None
        self.next_sync = 0
        self.provider = QFileIconProvider()
        self.icons = {}
        self.scanning = self.pool.submit(installed)
        self.today = dt.date.today()
        self.week = weekly.week_start(self.today)
        self.expanded = set()
        self.kind = 0
        self.current = 0
        self.last_notification = None
        self.inventory_ready = False
        self.signatures = {}
        main = QHBoxLayout(self)
        main.setContentsMargins(0,0,0,0)
        main.setSpacing(0)
        rail = add(main,QFrame())
        rail.setFixedWidth(205)
        rail.setObjectName("rail")
        side = QVBoxLayout(rail)
        side.setContentsMargins(13,28,13,22)
        side.setSpacing(15)
        brand = row(side)
        text(brand,"").setPixmap(QApplication.windowIcon().pixmap(36,36))
        name = QVBoxLayout()
        brand.addLayout(name,1)
        text(name,"TempoLens","brand")
        text(name,"Activity monitor","muted")
        self.nav = add(side,QListWidget(),1)
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for symbol,title in zip("▦◴◷▤◎⇄☷",PAGES):
            QListWidgetItem(symbol+"    "+title,self.nav)
        self.status = text(side,"","status")
        self.pause = button(side,"Pause tracking",self.toggle)
        self.canvas = add(main,AmbientCanvas(self),1)
        surface = QVBoxLayout(self.canvas)
        surface.setContentsMargins(0,0,0,0)
        self.scroll = add(surface,QScrollArea(),1)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        root = QWidget()
        self.scroll.setWidget(root)
        self.scroll.viewport().setAutoFillBackground(False)
        root.setAutoFillBackground(False)
        self.body = QVBoxLayout(root)
        self.body.setContentsMargins(29,28,29,28)
        self.body.setSpacing(19)
        top = row(self.body)
        heading = QVBoxLayout()
        top.addLayout(heading,1)
        self.title = text(heading,"","heading")
        self.subtitle = text(heading,"","subtitle")
        self.today_label = text(top,"","muted")
        self.date = add(top,QDateEdit(self.today))
        self.date.setCalendarPopup(True)
        self.date.setMaximumDate(self.today)
        self.date.setDisplayFormat("dd MMM yyyy")
        self.week_nav = add(self.body,QWidget())
        line = QHBoxLayout(self.week_nav)
        button(line,"‹  Previous",lambda:self.shift(-1))
        self.week_label = text(line,"","section",1)
        self.week_label.setAlignment(Qt.AlignCenter)
        self.forward = button(line,"Next  ›",lambda:self.shift(1))
        self.filters = add(self.body,QWidget())
        line = QVBoxLayout(self.filters)
        line.setContentsMargins(0,0,0,0)
        devices = row(line)
        self.scope = add(devices,Picker())
        self.scope.setAccessibleName("Devices")
        self.scope.addItem("All devices","all")
        self.scope.addItem("This PC","local")
        self.merge = add(devices,self.switch("Merge matching apps and websites","merge",True))
        self.merge.setToolTip("Combine matching entries in All devices. This preference is saved even when viewing one device.")
        self.web = add(line,self.switch("Merge websites across browsers","browserMerge",True))
        self.hero = panel(self.body,"hero",True)
        summary = QVBoxLayout()
        self.hero.addLayout(summary)
        line = row(summary)
        self.mode = add(line,Picker())
        self.mode.setAccessibleName("Report time")
        self.mode.addItems(weekly.TIME_LABELS)
        self.info = text(line,"ⓘ","muted")
        self.total = text(summary,"","total")
        self.peak = text(summary,"","status")
        self.chart_hint = "Hourly activity"
        self.chart = add(self.hero,Hours(),1)
        self.chart.setAccessibleName(self.chart_hint)
        self.app_tools = add(self.body,QWidget())
        tools = QVBoxLayout(self.app_tools)
        line = row(tools)
        add(line,Segments(["Applications","Websites"],0,self.change_kind))
        self.search = add(line,QLineEdit(),1)
        self.search.setPlaceholderText("Search applications")
        self.hide_apps = add(tools,self.switch("Hide system apps","hideSystem",True))
        self.results = QVBoxLayout()
        self.results.setSpacing(16)
        self.body.addLayout(self.results)
        self.note = text(self.body,"","muted")
        self.note.setWordWrap(True)
        self.browser_box = add(self.body,QWidget())
        browser_layout = QVBoxLayout(self.browser_box)
        self.profiles = {}
        self.browser_dots = {}
        self.store_buttons = {}
        for browser in ("Brave","Chrome","Firefox"):
            ident = BROWSERS[browser]
            line = panel(browser_layout,"panel",True)
            icon = text(line,"◎","section")
            icon.setFixedSize(40,40)
            icon.setAlignment(Qt.AlignCenter)
            if browser=="Firefox":
                icon.setPixmap(QIcon(str(HERE/"firefox.png")).pixmap(38,38))
            details = QVBoxLayout()
            line.addLayout(details,1)
            text(details,browser,"section")
            status_line = row(details)
            status_line.setSpacing(6)
            dot = text(status_line,"")
            dot.setFixedSize(9,9)
            self.browser_dots[browser] = dot
            self.profiles[browser] = (ident,icon,text(status_line,"","muted",1))
            firefox = browser=="Firefox"
            url = "https://addons.mozilla.org/firefox/addon/tempolens/" if firefox else store_url(assets/"store-extension-id.txt")
            self.store_buttons[browser] = button(
                line, "Open Firefox Add-ons" if firefox else "Open Chrome Web Store",
                lambda b=browser,u=url: self.open_store(b,u))
        text(browser_layout,"Install TempoLens in each profile. Check the extension popup for connection status.","muted").setWordWrap(True)
        self.sync_page = add(self.body,QWidget())
        self.build_sync(QVBoxLayout(self.sync_page))
        self.settings = add(self.body,QWidget())
        self.build_settings(QVBoxLayout(self.settings))
        self.body.addStretch()
        self.menu = QMenu()
        self.menu.addAction("Open dashboard",self.reveal)
        self.action = self.menu.addAction("Pause tracking",self.toggle)
        self.menu.addAction("Stop Tracker",QApplication.quit)
        self.tray = QSystemTrayIcon(QApplication.windowIcon(),self)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda reason: self.reveal() if reason==QSystemTrayIcon.Trigger else None)
        self.tray.messageClicked.connect(self.open_week)
        self.tray.show()
        self.style_app()
        self.resize_timer = QTimer(self)
        self.resize_timer.setSingleShot(True)
        self.resize_timer.timeout.connect(self.refresh)
        QApplication.styleHints().colorSchemeChanged.connect(self.style_app)
        self.nav.currentRowChanged.connect(self.navigate)
        self.date.dateChanged.connect(self.refresh)
        self.scope.currentIndexChanged.connect(self.refresh)
        self.search.textChanged.connect(self.refresh)
        self.mode.currentIndexChanged.connect(self.change_mode)
        self.nav.setCurrentRow(0)
        QTimer.singleShot(60,lambda:self.refresh(reveal=True) if self.isVisible() else None)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.watcher = QFileSystemWatcher([str(ROOT/"Inbox")],self)
        self.watcher.directoryChanged.connect(lambda: self.tick() if any((ROOT/"Inbox").glob("*.json")) else None)
        self.tick()
        self.focus_timer = QTimer(self)
        self.focus_timer.setSingleShot(True)
        self.focus_timer.timeout.connect(self.tick)
        import ctypes as c
        cb = c.WINFUNCTYPE(None,c.c_void_p,c.c_ulong,c.c_void_p,c.c_long,c.c_long,c.c_ulong,c.c_ulong)
        self.callback = cb(lambda *_:self.focus_timer.start(80))
        hook = c.windll.user32.SetWinEventHook
        hook.restype = c.c_void_p
        self.hook = hook(3,3,None,self.callback,0,0,0)

    def resizeEvent(self,event):
        if hasattr(self,"resize_timer"):
            self.resize_timer.start(120)

    def switch(self,title,key,default=False):
        return Switch(title,self.s.get(key,default),lambda v:self.option(key,v))

    def style_app(self,*_):
        theme = self.s.get("theme","System")
        self.dark = theme=="Dark" or (theme=="System" and QApplication.styleHints().colorScheme()==Qt.ColorScheme.Dark)
        bg,side,card,line,ink,muted,accent,mint,blue,selection = (
            ("#0c101a","#141929","#1c2333","#354059","#f3f5fc","#b6c1d7","#bba7ff","#62dfbf","#7dcaff","#3e3563")
            if self.dark else ("#f6f6fb","#eeeef6","#ffffff","#dcdce8","#262438","#63637d","#6347cc","#1f8c6e","#2e6bd4","#6347cc"))
        first,last = ("#302953","#143343") if self.dark else ("#e7e2f9","#ffffff")
        self.accent,self.blue = accent,blue
        self.canvas.theme(self.dark)
        QApplication.instance().setStyleSheet(f"""
            QWidget {{color:{ink};font: 13px 'Segoe UI';background:transparent;}}
            QDialog, QMenu, QAbstractItemView {{background:{bg};}}
            QFrame#rail, QListWidget {{background:{side};border:0;}}
            QListWidget::item {{padding:12px 10px;border-radius:10px;margin:2px;}}
            QListWidget::item:hover, QPushButton:hover {{background:{line};}}
            QListWidget::item:selected {{background:{selection};color:white;font-weight:600;}}
            QListWidget::item:focus {{outline:none;}}
            QFrame#panel {{background:{card};border:1px solid {line};border-radius:18px;}}
            QFrame#hero {{background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {first},stop:1 {last});border-radius:20px;border:1px solid {line};}}
            QLabel#heading {{font:700 32px 'Segoe UI';}}
            QLabel#brand,QLabel#section {{font:600 16px 'Segoe UI';}}
            QLabel#total {{font:600 43px 'Segoe UI';}}
            QLabel#subtitle {{font-size:14px;color:{muted};}}
            QLabel#muted {{font-size:12px;color:{muted};}}
            QLabel#status {{color:{mint};font-weight:600;}}
            QLabel#app {{color:{accent};font-weight:600;}}
            QLabel#site {{color:{blue};font-weight:600;}}
            QPushButton,QComboBox,QLineEdit,QAbstractSpinBox {{
                background:rgba(130,130,180,32);border:1px solid {line};border-radius:9px;padding:8px 10px;}}
            QPushButton {{background:{side};font-weight:500;padding:9px 14px;}}
            QPushButton:hover {{background:{line};border-color:{accent};}}
            QPushButton:pressed {{background:{selection};color:white;}}
            QPushButton#expand {{color:{accent};background:rgba(130,105,215,24);border:0;font-weight:600;}}
            QPushButton#expand:hover {{background:rgba(130,105,215,48);}}
            QComboBox {{background:{card};padding:7px 30px 7px 12px;border-radius:10px;font-weight:500;}}
            QComboBox:hover,QComboBox:focus,QComboBox:on {{border:1px solid {accent};}}
            QComboBox::drop-down {{width:0px;border:0;}}
            QComboBox::down-arrow {{image:none;width:0px;}}
            QComboBox QListView {{background:{card};color:{ink};padding:5px;border:1px solid {line};outline:0;}}
            QComboBox QListView::item {{padding:8px 10px;border-radius:6px;}}
            QComboBox QListView::item:selected {{background:{selection};color:white;}}
            QPushButton#segment {{background:transparent;border:0;}}
            QPushButton#segment:pressed {{color:{ink};}}
            QPushButton:checked {{font-weight:600;}}
            QPushButton:disabled {{color:{muted};}}
            QPushButton:focus,QLineEdit:focus {{border:1px solid {accent};}}
            QMenu::item:selected {{background:{selection};color:white;}}
            QToolTip {{background:{card};color:{ink};padding:7px;border:1px solid {line};}}
            QScrollBar:vertical {{width:8px;background:transparent;}}
            QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
            QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {{background:transparent;}}
            QScrollBar::handle:vertical {{background:{line};border-radius:5px;min-height:40px;}}
        """)

    def option(self, key, value):
        if key == "startup":
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as reg:
                if value:
                    exe = f'"{sys.executable}"'
                    if not getattr(sys, "frozen", False):
                        exe += f' "{__file__}"'
                    winreg.SetValueEx(reg, "TempoLens", 0, winreg.REG_SZ, exe+" --tray")
                else:
                    try:
                        winreg.DeleteValue(reg, "TempoLens")
                    except FileNotFoundError:
                        pass
        self.s[key] = value
        self.t.save()

        if key=="theme":
            self.style_app()
        if key=="hideSystem":
            for widget in [self.hide_apps,self.hide_settings]:
                if widget.isChecked()!=value:
                    widget.setChecked(value)
        self.refresh()

    def navigate(self,n):
        viewport = self.scroll.viewport()
        if self.isVisible() and self.current != n:
            if hasattr(self,"cover"):
                self.cover.hide()
                self.cover.deleteLater()
            snapshot = viewport.grab()
            self.cover = QLabel(self.canvas)
            self.cover.setPixmap(snapshot)
            self.cover.setGeometry(self.scroll.geometry())
            self.cover.setAttribute(Qt.WA_TransparentForMouseEvents)
            effect = QGraphicsOpacityEffect(self.cover)
            self.cover.setGraphicsEffect(effect)
            self.cover.show()
            def fade(value, cover=self.cover):
                effect.setOpacity(value)
                if value<=0:
                    cover.hide()
                    cover.clear()
            animate(self.cover,1,0,fade,280)
        self.current = n
        self.title.setText(PAGES[n])
        self.subtitle.setText(SUBS[n])
        self.today_label.setVisible(n==0)
        self.date.setVisible(n==2)
        self.week_nav.setVisible(n==1)
        self.filters.setVisible(n<4)
        self.hero.parentWidget().setVisible(n<3)
        self.chart.setVisible(n!=1)
        self.app_tools.setVisible(n==3)
        self.browser_box.setVisible(n==4)
        self.sync_page.setVisible(n==5)
        self.settings.setVisible(n==6)
        self.note.setVisible(n<3)
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(self.s.get("time"+str(n),0))
        self.mode.blockSignals(False)
        self.scroll.verticalScrollBar().setValue(0)
        self.refresh(reveal=True)
        if n>=4:
            self.update_page(time.monotonic())

    def shift(self, direction):
        self.week = min(self.week+dt.timedelta(weeks=direction), weekly.week_start(self.today))
        self.refresh(reveal=True)

    def change_kind(self,index):
        self.kind = index
        self.search.setPlaceholderText("Search websites" if index else "Search applications")
        self.search.clear()
        self.refresh(reveal=True)

    def change_mode(self,index):
        self.option("time"+str(self.current),index)

    def refresh(self,*_,reveal=False):
        n = self.current
        if n>=4:
            clear(self.results)
            self.last_rows = None
            return
        with self.server.lock:
            peers = self.server.peers.copy()
        self.scope.blockSignals(True)
        for index in range(self.scope.count()-1,1,-1):
            if self.scope.itemData(index) not in peers:
                self.scope.removeItem(index)
        for key, peer in peers.items():
            if self.scope.findData(key)<0:
                self.scope.addItem(peer["name"]+" · "+peer["platform"],key)
        self.scope.blockSignals(False)
        self.scope.setVisible(bool(peers))
        self.scope.setEnabled(bool(peers))
        scope = self.scope.currentData()
        self.merge.setVisible(n in (0, 2) or (bool(peers) and scope=="all"))
        self.today_label.setText(self.today.strftime("%a, %b %d"))
        start = [self.today,self.week,self.date.date().toPython(),self.today][n]
        end = start+dt.timedelta(days=6 if n==1 else 0)
        self.week_label.setText(start.strftime("%b %d")+" – "+end.strftime("%b %d, %Y"))
        self.forward.setEnabled(self.week<weekly.week_start(self.today))
        mode = weekly.TIME_MODES[self.mode.currentIndex()]
        hint = ["Focused app time, excluding idle time.","Time running in the background, including idle time.",
                "Foreground plus background, summed across apps."][self.mode.currentIndex()]
        self.info.setToolTip(hint)
        self.info.setAccessibleName(hint)
        lo,hi,prior = start.isoformat(),end.isoformat(),(start-dt.timedelta(days=7)).isoformat()
        hours = [0]*24
        previous = 0
        data = []
        devices = {"local":dict(self.s,inventory=self.t.inventory),**peers}
        for key,device in devices.items():
            if scope not in ("all",key):
                continue
            for b in device["buckets"].values():
                if n!=3 and not lo<=b["day"]<=hi:
                    if n==1 and prior<=b["day"]<lo and self.counts(b):
                        previous += weekly.time_seconds(b,mode)
                    continue
                if self.counts(b):
                    hours[b["hour"]] += weekly.time_seconds(b,mode)
                for entry in project(b,self.s.get("browserMerge",True)):
                    data.append(dict(entry,name=display_name(entry),_device=key))
            if n==3 and self.kind==0:
                for a in device.get("inventory",[]):
                    data.append(dict(a,name=display_name(a),kind="app",foreground=0,background=0,_device=key))
        total = sum(hours)
        if self.total.text()!=duration(total):
            self.total.setText(duration(total))
            if not hasattr(self,"number_effect"):
                self.number_effect = QGraphicsOpacityEffect(self.total)
                self.total.setGraphicsEffect(self.number_effect)
            animate(self.total,.65,1,self.number_effect.setOpacity,220)
        if n==1:
            delta = total-previous
            self.peak.setText("Prior week   "+duration(previous)+"     "+("↑ " if delta>0 else "↓ " if delta<0 else "= ")+duration(abs(delta)))
        elif n<3:
            self.chart.show_values(hours,reveal)
            peak = max(hours)
            self.peak.setText(f"Peak {hours.index(peak):02}:00  ·  "+duration(peak) if peak else "")
        self.note.setText("Website time is included in browser time. "+(
            "Offline devices may have incomplete data. Hourly history has no visit counts." if n==1 else
            "Background time includes idle time while Windows is awake and unlocked."))
        merged = self.s.get("merge",True)
        groups = [None] if merged or scope!="all" or not peers else list(devices)
        model = []
        for group in groups:
            source = data if group is None else [b for b in data if b["_device"]==group]
            kinds = [["app","site"][self.kind]] if n==3 else ["app","site"]
            lists = []
            for kind in kinds:
                rows = aggregate_rows(source,kind,self.s,merged,n!=3,None if n==3 else mode)
                if n==3:
                    rows = [r for r in rows if self.search.text().casefold() in r["name"].casefold()]
                lists.append(rows)
            model.append((group,lists))
        signature = (n,self.kind,self.width()<890,frozenset(self.expanded),scope,self.dark,
                     [(group,[[(r["name"],r["ids"],r["mode"],r["system"],r["device_modes"])
                        for r in rows] for rows in lists]) for group,lists in model])
        if signature==getattr(self,"last_rows",None):
            for group,lists in model:
                for kind,rows in zip(kinds,lists):
                    for index,widgets in enumerate(self.metrics[(n,group,kind)]):
                        self.update_metric(widgets,rows[index],rows[0]["total"],peers)
            return
        self.last_rows = signature
        self.metrics = {}
        clear(self.results)
        for group,lists in model:
            if group:
                text(self.results,"This PC" if group=="local" else peers[group]["name"]+" · "+peers[group]["platform"],"section")
            layout = row(self.results) if n!=3 and self.width()>=890 else self.results
            for i,rows in enumerate(lists):
                kind = ["app","site"][self.kind if n==3 else i]
                self.ranking(layout,rows,kind,(n,group,kind),peers)

    def counts(self,b):
        return b["kind"]=="app" and not self.s["systemOverrides"].get(b["id"],b["system"])

    def update_metric(self,widgets,r,peak,peers):
        name,value,bar = widgets
        tip = r["name"]+" · "+str(int(r["total"]))+"s\n"+mode_breakdown(r,peers).replace("This Ubuntu PC","This PC")
        name.setToolTip(tip)
        if bar is None:
            value.setText(("System" if r["system"] else "App" if r["kind"]=="app" else "Site")
                          +" · "+duration(r["foreground"])+" foreground")
        else:
            value.setText(duration(r["total"]))
            value.setToolTip(tip)
            bar.setToolTip(tip)
            bar.setValue(max(1,int(1000*r["total"]/peak)))

    def ranking(self,layout,rows,kind,key,peers):
        self.metrics[key] = []
        box = panel(layout)
        if isinstance(layout,QHBoxLayout):
            layout.setStretch(layout.count()-1,1)
        title = row(box)
        apps = kind=="app"
        text(title,"▤" if apps else "◎",kind)
        text(title,"Applications" if apps else "Websites","section",1)
        rules = self.current==3
        text(title,f"{len(rows)} items" if rules else "TOP","muted")
        if not rows:
            box.addSpacing(32)
            text(box,"No matching items" if rules else "No activity yet","section")
            if not rules:
                text(box,"Use your PC to begin collecting activity." if apps else "Connect your browser to see sites here.","muted").setWordWrap(True)
            box.addSpacing(32)
        expanded = key in self.expanded
        for index,r in enumerate(rows if expanded else rows[:10]):
            line = row(box)
            icon = text(line,r["name"][:1].upper(),kind)
            icon.setFixedSize(32,32)
            icon.setAlignment(Qt.AlignCenter)
            image = self.icon(kind,r["ids"])
            if image and not image.isNull():
                pixmap = image.pixmap(30,30)
                if not pixmap.isNull():
                    icon.setPixmap(pixmap)
            detail = QVBoxLayout()
            line.addLayout(detail,1)
            name = text(detail,r["name"])
            if index==10:
                name.setObjectName("firstExtra")
            name.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            name.setMinimumSize(76, name.fontMetrics().height()+4)
            name.setAccessibleName(r["name"])
            if rules:
                value = text(detail,"","muted")
                bar = None
                combo = add(line,Picker())
                combo.addItems((["Mixed"] if r["mode"]=="Mixed" else [])+modes)
                combo.setCurrentText(r["mode"])
                combo.setToolTip(mode_breakdown(r,peers).replace("This Ubuntu PC","This PC"))
                combo.setAccessibleName(r["name"]+" timing")
                combo.textActivated.connect(lambda v,item=r:self.rule(item,v))
                if apps:
                    button(line,"Mark as user app" if r["system"] else "Mark as system app",lambda item=r:self.mark(item))
            else:
                value = text(line,"",kind)
                bar = add(box,QProgressBar())
                bar.setRange(0,1000)
                bar.setTextVisible(False)
                bar.setFixedHeight(4)
                bar.setStyleSheet("QProgressBar {border:0;background:rgba(130,135,178,50);border-radius:2px;} QProgressBar::chunk {border-radius:2px;background:"+(
                    self.accent if apps else self.blue)+";}")
            widgets = (name,value,bar)
            self.metrics[key].append(widgets)
            self.update_metric(widgets,r,rows[0]["total"],peers)
        if len(rows)>10:
            more = button(box,"Show less  ⌃" if expanded else f"Show more  ·  {len(rows)-10} remaining  ⌄",lambda:self.expand(key))
            more.setObjectName("expand")
            more.setProperty("ranking",str(key))
            more.setCursor(Qt.PointingHandCursor)
        box.addStretch()

    def icon(self,kind,ids):
        for ident in ids:
            key = ("app:" if kind=="app" else "")+ident
            path = ROOT/"Icons"/(hashlib.sha256(key.lower().encode()).hexdigest()+".png")
            if path.exists():
                stamp = path.stat().st_mtime_ns
                if self.signatures.get(key)!=stamp:
                    self.icons[key] = QIcon(str(path))
                    self.signatures[key] = stamp
                return self.icons[key]
            if kind=="app" and ident in self.t.paths:
                icon = self.provider.icon(QFileInfo(str(self.t.paths[ident])))
                icon.pixmap(48,48).save(str(path))
                return icon
        return None

    def expand(self,key):
        bar = self.scroll.verticalScrollBar()
        before = bar.value()
        self.expanded.symmetric_difference_update({key})
        self.refresh()
        def settle():
            if self.current!=key[0]:
                return
            control = next((b for b in self.scroll.findChildren(QPushButton,"expand")
                            if b.isVisible() and b.property("ranking")==str(key)),None)
            if control is None:
                return
            opening = key in self.expanded
            anchor = control.parentWidget().findChild(QLabel,"firstExtra") if opening else control
            if anchor is None:
                return
            y = anchor.mapTo(self.scroll.widget(),anchor.rect().topLeft()).y()
            height = self.scroll.viewport().height()
            target = y - (height//3 if opening else height-85)
            target = max(0,min(target,bar.maximum()))
            bar.setValue(before)
            animate(bar,bar.value(),target,lambda value:bar.setValue(round(value)),340)
        QTimer.singleShot(16,settle)

    def rule(self,r,mode):
        if mode in modes:
            for ident in r["ids"]:
                self.s["modes"][r["kind"]+":"+ident] = mode
            self.t.save()
            self.refresh()

    def mark(self,r):
        for ident in r["ids"]:
            self.s["systemOverrides"][ident] = not r["system"]
        self.t.save()
        self.refresh()

    def build_settings(self,layout):
        layout.setSpacing(16)
        box = panel(layout)
        text(box,"Appearance","section")
        add(box,Segments(THEMES,THEMES.index(self.s.get("theme","System")),lambda i:self.option("theme",THEMES[i])))
        box = panel(layout)
        add(box,self.switch("Weekly insight notifications","notify"))
        add(box,self.switch("Start TempoLens at login","startup"))
        text(box,"System tray tracking","section")
        text(box,"Closing the dashboard keeps tracking active. Choose Stop Tracker in the tray to exit.","muted").setWordWrap(True)
        self.power = text(box,"","muted")
        box = panel(layout)
        self.pause_control = add(box,Switch("Pause all tracking",self.s["paused"],lambda v:self.toggle() if v!=self.s["paused"] else None))
        self.hide_settings = add(box,self.switch("Hide system applications","hideSystem",True))
        line = row(box)
        text(line,"Mark PC idle after","",1)
        idle = add(line,Picker())
        idle.setAccessibleName("Mark PC idle after")
        for minutes in sorted({1,5,10,15,self.s["idleSeconds"]//60}):
            idle.addItem(f"{minutes} minute"+("s" if minutes!=1 else ""),minutes*60)
        idle.setCurrentIndex(idle.findData(self.s["idleSeconds"]))
        idle.activated.connect(lambda _:self.option("idleSeconds",idle.currentData()))
        text(box,"Foreground time stops after this threshold. Background time continues while awake and unlocked.","muted").setWordWrap(True)
        box = panel(layout)
        text(box,"Local history","section")
        text(box,"Activity is stored on this PC in your local application data folder.","muted")
        line = row(box)
        button(line,"Show data folder",lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(ROOT))))
        button(line,"Delete history",self.delete_history)

    def build_sync(self,layout):
        layout.setSpacing(16)
        box = panel(layout)
        text(box,"Pairing","section")
        self.connection = text(box,"Choose the same network on both devices.","status")
        self.connection.setWordWrap(True)
        self.role = add(box,Segments(["Generate pairing code","Enter pairing code"],int(bool(self.pair)),self.sync_ui))
        transports = ["local","tailscale","vpn"]
        self.network = add(box,Segments(["Local network","Tailscale","Custom VPN"],
                           transports.index((self.pair or {}).get("transport","local")),self.sync_ui))
        self.help = text(box,"","muted")
        self.help.setWordWrap(True)
        self.address = add(box,QLineEdit(local_address()))
        self.address.setAccessibleName("Host IPv4 address")
        self.peer = add(box,QLineEdit())
        self.peer.setPlaceholderText("Other device VPN IPv4 address")
        self.code = add(box,QLineEdit())
        self.code.setEchoMode(QLineEdit.Password)
        self.code.setPlaceholderText("Paste a private pairing code")
        self.actions = row(box)
        box = panel(layout)
        text(box,"Synced devices","section")
        self.devices = text(box,"","muted")
        self.sync_ui()

    def delete_history(self):
        if QMessageBox.question(self,"Delete local history?","Remove all activity totals recorded on this PC?",
                                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            with self.t.lock:
                self.s["buckets"].clear()
                self.t.activity = None
                self.t.save()

    def transport(self):
        return ["local","tailscale","vpn"][self.network.index]

    def sync_ui(self,*_):
        clear(self.actions)
        generate = self.role.index==0
        hosting = bool(self.server.server)
        self.network.setEnabled(not hosting and not self.pair)
        self.help.setText(["Use a trusted private network.","Connect both devices to the same tailnet. Enter the host Tailscale IPv4.",
                           "Connect both devices to your VPN. Enter both private IPv4 addresses on the host."][self.network.index]+
                          " Pairing shares activity, domains and icons with trusted devices.")
        self.address.setVisible(generate and not hosting and not self.pair)
        self.peer.setVisible(generate and not hosting and not self.pair and self.network.index==2)
        self.code.setVisible(not generate and not hosting and not self.pair)
        if hosting:
            button(self.actions,"Copy pairing code",self.copy_code)
            button(self.actions,"Reset pairing code",self.revoke)
            button(self.actions,"Stop hosting",self.stop_host)
        elif self.pair:
            button(self.actions,"Sync now",self.sync_now)
            button(self.actions,"Replace pairing",self.replace)
            button(self.actions,"Disconnect and keep history",self.disconnect_peer)
        elif generate:
            button(self.actions,"Enable sync server",self.host)
        else:
            button(self.actions,"Pair device",self.join)

    def replace(self):
        if self.job:
            return
        value,ok = QInputDialog.getText(self,"Replace pairing","New code for the selected network",QLineEdit.Password)
        if ok:
            self.code.setText(value)
            self.join()

    def sync_now(self):
        self.next_sync = 0
        self.tick()

    def copy_code(self):
        QApplication.clipboard().setText(self.server.pairing_code(self.address.text().strip()))
        self.connection.setText("Hosting · Code copied. Share privately.")

    def revoke(self):
        if QMessageBox.question(self,"Reset pairing code?","All clients will need to pair again.",
                                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.server.rotate_token()
            self.connection.setText("Previous code revoked.")

    def stop_host(self):
        self.server.stop()
        self.connection.setText("Hosting stopped.")
        self.sync_ui()

    def host(self):
        try:
            address = str(vpn_ipv4(self.address.text()))
            self.server.start(self.transport(),address,address,self.peer.text())
            self.connection.setText("Hosting · Copy the code to pair another device.")
            self.sync_ui()
        except (OSError,ValueError,RuntimeError):
            self.connection.setText("Check the addresses, port 47832 and OpenSSL installation.")

    def join(self):
        try:
            self.pair = parse_pairing(self.code.text(),self.transport())
            self.code.clear()
            self.sync_ui()
            self.sync_now()
        except ValueError:
            self.connection.setText("Check the pairing code and network type.")

    def disconnect_peer(self):
        if self.job:
            self.connection.setText("Wait for the current sync to finish.")
            return
        self.pair = None
        self.pairfile.unlink(missing_ok=True)
        self.connection.setText("Disconnected · History retained")


        self.sync_ui()

    def open_week(self):
        self.week = weekly.week_start(self.today)-dt.timedelta(days=7)
        self.nav.setCurrentRow(1)
        self.reveal()

    def notify(self):
        start = weekly.due(self.today,self.s.get("lastWeek"),self.s.get("notify"),True)
        if not start or self.last_notification==start:
            return
        self.last_notification = start
        summary = weekly.aggregate(self.s["buckets"].values(),start,self.s["systemOverrides"])
        if summary["has_data"]:
            details = [duration(summary["total"])+" foreground"]
            for title,kind in [("Apps","apps"),("Sites","sites")]:
                details.append(title+" · "+", ".join(name+" "+duration(v) for name,v in summary[kind][:3]))
            self.tray.showMessage("Weekly insights","\n".join(details))
            self.s['lastWeek'] = start.isoformat()
            self.t.save()

    def tick(self):
        if self.scanning and self.scanning.done():
            self.t.paths.update(self.scanning.result())
            self.scanning = None
            self.inventory_ready = True
        if dt.date.today()!=self.today:
            follow = self.week==weekly.week_start(self.today)
            self.today = dt.date.today()
            if follow:
                self.week = weekly.week_start(self.today)
            self.date.setMaximumDate(self.today)
        self.t.tick(sample())
        battery = psutil.sensors_battery()
        unplugged = battery and not battery.power_plugged
        interval = 15000 if unplugged else 5000
        if self.timer.interval()!=interval:
            self.timer.start(interval)
        self.power.setText("On battery · 15 second checks · 2 minute sync" if unplugged else "External power · 5 second checks · 1 minute sync")
        self.notify()
        now = time.monotonic()
        if self.job and self.job.done():
            try:
                self.job.result()
                private_write(self.pairfile, self.pair)
                self.connection.setText("Synced at "+time.strftime("%H:%M"))
            except Exception:
                self.connection.setText("Sync failed. Check the host and code. Retrying in one minute.")
            self.job = None
            self.next_sync = now+(120 if unplugged else 60)
        if self.pair and not self.job and now >= self.next_sync:
            self.connection.setText("Syncing…")
            self.job = self.pool.submit(sync_once, self.server, self.pair)
        paused = self.s["paused"]
        status = "Paused" if paused else "Locked" if self.t.locked else "Idle" if self.t.idle else "Tracking"
        self.tray.setToolTip("TempoLens · "+status)
        self.pause.setText("Resume tracking" if paused else "Pause tracking")
        self.action.setText(self.pause.text())

        self.pause_control.setChecked(paused)
        self.status.setText("●  "+("Tracking enabled" if status=="Tracking" else status))
        if self.isVisible() and not self.isMinimized():
            self.update_page(now)

    def open_store(self, browser, url):
        path = browser_path(self.profiles[browser][0])
        if path is None:
            self.update_page(time.monotonic())
            return
        try:
            subprocess.Popen([str(path), url], cwd=str(path.parent))
        except OSError:
            self.update_page(time.monotonic())
            QMessageBox.warning(self, "TempoLens", f"Could not open {browser}. Check its installation.")

    def update_page(self,now):
        if self.current==4:
            running = {a["id"] for a in (self.t.activity or {}).get("apps",[])}
            for browser,(ident,icon,detail) in self.profiles.items():
                reports = [r for (b,_),(seen,r) in self.t.browser.items() if b==browser and now-seen<150]
                active = sum(not r.get("paused") for r in reports)
                path = browser_path(ident)
                self.store_buttons[browser].setVisible(path is not None)
                status = "Disconnected" if path else "Not installed"
                connected = bool(path and ident in running and reports)
                if connected:
                    status = ("Connected" if active else "Paused") + f" · {active} active · {len(reports)} profiles"
                dot = self.browser_dots[browser]
                dot.setVisible(bool(path))
                color = "#30bd8b" if connected and active else "#f4bd27"
                dot.setStyleSheet(f"background-color:{color};border-radius:4px;")
                detail.setText(status)
                image = self.icon("app",[ident])
                if image and not image.isNull():
                    icon.setPixmap(image.pixmap(38,38))
        elif self.current==5:
            with self.server.lock:
                self.devices.setText("\n".join(p["name"]+" · "+p["platform"]+"    "+
                    (time.strftime("%d %b %H:%M",time.localtime(self.server.sync_times[k])) if k in self.server.sync_times else "Offline")
                    for k,p in self.server.peers.items()) or "No devices synced yet.")
        elif self.current==6:
            return
        elif self.current!=3 or self.inventory_ready:
            self.inventory_ready = False
            self.refresh()

    def toggle(self):
        self.t.tick(sample())
        self.option("paused", not self.s["paused"])
        self.tick()

    def reveal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.update_page(time.monotonic())

    def closeEvent(self, event):
        self.hide()
        event.ignore()

    def shutdown(self):
        import ctypes as c
        c.windll.user32.UnhookWinEvent(c.c_void_p(self.hook))
        self.timer.stop()
        self.t.save()
        self.tray.hide()
        (ROOT / "heartbeat").unlink(missing_ok=True)
        self.pool.shutdown()
        self.server.close()


if __name__ == "__main__":
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TempoLens.Desktop")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(logo)))
    app.setQuitOnLastWindowClosed(False)
    ROOT.mkdir(exist_ok=True)
    lock = QLockFile(str(ROOT / "tracker.lock"))
    if not lock.tryLock(0):
        QMessageBox.information(None, "TempoLens", "Open TempoLens from the system tray.")
        sys.exit()
    git_bin = os.path.join(os.environ["ProgramFiles"], "Git", "usr", "bin")
    os.environ["PATH"] = git_bin+os.pathsep+os.environ["PATH"]
    window = Window()
    app.aboutToQuit.connect(window.shutdown)
    if "--tray" not in sys.argv:
        window.show()
    sys.exit(app.exec())
