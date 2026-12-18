#!/usr/bin/python3
import datetime as dt
import hashlib
from grouping import aggregate_rows
import json
from pathlib import Path
import subprocess
import sys

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from tracker import Tracker, ROOT, SYSTEM
from sync import SyncServer, local_address, private_write

HERE = Path(__file__).resolve().parent

def duration(value):
    seconds = max(0, int(value))
    minutes = seconds // 60
    return f"{minutes // 60}h {minutes % 60}m" if minutes >= 60 else f"{minutes}m" if minutes else f"{seconds}s"

def label(text, style=None, xalign=0):
    w = Gtk.Label(label=str(text), xalign=xalign)
    if style: w.add_css_class(style)
    return w

def box(vertical=True, spacing=12):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing)

def button(text, action, style=None):
    b = Gtk.Button(label=text)
    if style: b.add_css_class(style)
    b.connect("clicked", lambda *_: action())
    return b

def expand(widget):
    widget.set_hexpand(True)
    return widget

def card():
    w = box(True, 12)
    w.add_css_class("card")
    return w

CSS = """
window, .root { background: #f5f5fa; color: #252638; }
.root.dark { background: #11131b; color: #edf0fa; }
.sidebar { background: #eaeaf3; padding: 20px 12px; }
.dark .sidebar { background: #191c27; }
.content { padding: 28px 32px; }
.card { background: #ffffff; border: 1px solid #dedeea; border-radius: 18px; padding: 18px; }
.dark .card { background: #1b1e2a; border-color: #303446; }
.hero { background: #e9e3ff; border: 1px solid #d4c7ff; border-radius: 20px; padding: 22px; }
.dark .hero { background: #28213d; border-color: #45395f; }
.title { font-size: 32px; font-weight: 750; }
.brand { font-size: 19px; font-weight: 750; }
.metric { font-size: 42px; font-weight: 700; }
.heading { font-size: 17px; font-weight: 700; }
.muted { color: #666a80; font-size: 12px; }
.dark .muted { color: #a0a5bd; }
.eyebrow { color: #696580; font-size: 10px; font-weight: 700; letter-spacing: 1px; }
.dark .eyebrow { color: #aaa5c6; }
.nav { padding: 10px 12px; border-radius: 10px; }
.nav { border: none; background: transparent; box-shadow: none; }
.nav:hover { background: alpha(#a995ff, 0.13); }
.nav:checked { background: #dcd3ff; color: #39276c; }
.dark .nav:checked { background: #3d335c; color: #eee8ff; }
.accent { background: #a995ff; color: #211741; font-weight: 700; }
progressbar progress { background: #a18bf5; border-radius: 8px; min-height: 5px; }
progressbar trough { background: alpha(#948bb8, 0.18); border-radius: 8px; min-height: 5px; }
"""

class TempoApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="local.tempolens.Desktop", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self.tracker = None
        self.server = None
        self.window = None
        self.page = "Today"
        self.scope = "all"
        self.expanded_devices = {"local"}
        self.kind = "app"
        self.search = ""
        self.theme = "System"
        self.settings = {}
        self.last_draw = 0
        self.peer_signature = ""

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.hold()
        for name, callback in (("dashboard", lambda: self.activate()),
                               ("toggle-pause", self.toggle_pause), ("stop", self.stop)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _action, _parameter, fn=callback: fn())
            self.add_action(action)
        self.tracker = Tracker()
        self.server = SyncServer(ROOT, lambda: self.tracker.snapshot(include_icons=True))
        config = ROOT / "ui.json"
        if config.exists(): self.settings = json.loads(config.read_text())
        self.theme = self.settings.get("theme", "System")
        self.style = Adw.StyleManager.get_default()
        self.apply_theme()
        self.style.connect("notify::dark", self.theme_changed)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        GLib.timeout_add_seconds(2, self.tracker.tick)
        GLib.timeout_add_seconds(10, self.refresh)
        if self.settings.get("syncEnabled"):
            try: self.server.start()
            except (OSError, subprocess.SubprocessError) as e:
                self.settings["syncError"] = str(e)
                self.settings["syncEnabled"] = False

    def do_activate(self):
        if not self.window:
            self.window = Adw.ApplicationWindow(application=self, title="TempoLens")
            self.window.set_default_size(1060, 740)
            self.window.connect("close-request", self.hide_window)
            outer = box(True, 0)
            header = Adw.HeaderBar()
            header.set_title_widget(Adw.WindowTitle.new("TempoLens", "Activity monitor"))
            outer.append(header)
            self.root = box(False, 0)
            self.root.add_css_class("root")
            outer.append(expand(self.root))
            self.window.set_content(outer)
            self.theme_changed()
            self.sidebar = box(True, 6)
            self.sidebar.add_css_class("sidebar")
            self.sidebar.set_size_request(190, -1)
            self.root.append(self.sidebar)
            brand = box(True, 3)
            brand.set_margin_bottom(24)
            identity = box(False, 9)
            mark = Gtk.Image.new_from_file(str(HERE / "browser-extension/icon.png"))
            mark.set_pixel_size(34)
            identity.append(mark)
            identity.append(label("TempoLens", "brand"))
            brand.append(identity)
            brand.append(label("Activity monitor", "muted"))
            self.sidebar.append(brand)
            self.sidebar.append(label("WORKSPACE", "eyebrow"))
            first = None
            for name in ("Today", "History", "Applications", "Browsers", "Device sync", "Settings"):
                b = Gtk.ToggleButton(label=name)
                b.add_css_class("nav")
                b.set_halign(Gtk.Align.FILL)
                if first: b.set_group(first)
                else: first = b
                b.connect("toggled", self.navigate, name)
                self.sidebar.append(b)
                if name == self.page: b.set_active(True)
            self.scroll = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
            self.root.append(self.scroll)
            self.render()
        self.window.present()

    def hide_window(self, *_):
        self.tracker.save()
        self.window.hide()
        return True

    def theme_changed(self, *_):
        if self.window and hasattr(self, "root"):
            if self.style.get_dark():
                self.root.add_css_class("dark")
            else:
                self.root.remove_css_class("dark")

    def apply_theme(self):
        schemes = {"System": Adw.ColorScheme.DEFAULT, "Light": Adw.ColorScheme.FORCE_LIGHT, "Dark": Adw.ColorScheme.FORCE_DARK}
        self.style.set_color_scheme(schemes.get(self.theme, Adw.ColorScheme.DEFAULT))

    def navigate(self, widget, name):
        if not widget.get_active(): return
        self.page = name
        self.search = ""
        if hasattr(self, "scroll"): self.render()

    def refresh(self):
        if self.window and self.window.get_visible():
            if self.page in ("Today", "History"):
                adjustment = self.scroll.get_vadjustment()
                position = adjustment.get_value()
                self.render()
                GLib.idle_add(lambda: (adjustment.set_value(position), False)[1])
            elif self.page == "Browsers":
                self.render()
            elif self.page == "Device sync":
                signature = ",".join(sorted(self.server.peers))
                if signature != self.peer_signature:
                    self.peer_signature = signature
                    if not hasattr(self, "sync_host") or not self.sync_host.has_focus():
                        self.render()
        return True

    def render(self):
        if not hasattr(self, "scroll"): return
        body = box(True, 20)
        body.add_css_class("content")
        self.scroll.set_child(body)
        body.append(label(self.page, "title"))
        if self.page in ("Today", "History"): self.report(body)
        elif self.page == "Applications": self.applications(body)
        elif self.page == "Browsers": self.browsers(body)
        elif self.page == "Device sync": self.sync_page(body)
        else: self.settings_page(body)

    def devices(self):
        peers = self.server.peers
        return {"local": self.tracker.snapshot(), **peers}

    def buckets(self, include_installed=False):
        devices = self.devices()
        result = []
        for key, device in devices.items():
            if self.scope not in ("all", key): continue
            label_name = device["platform"] if len(devices) > 1 and self.scope == "all" else ""
            result.extend(dict(b, _device=key, _label=label_name) for b in device["buckets"].values())
            if include_installed:
                for app in device.get("inventory", []):
                    result.append(dict(app, day="", hour=0, kind="app", foreground=0, background=0,
                                       _device=key, _label=label_name))
        return result

    def device_controls(self, body):
        devices = self.devices()
        if self.scope not in devices and self.scope != "all": self.scope = "all"
        if len(devices) < 2: return
        line = box(False)
        names = ["all"] + list(devices)
        combo = Gtk.DropDown.new_from_strings(["All devices", "This Ubuntu PC"] +
            [devices[k]["name"] + " · " + devices[k]["platform"] for k in names[2:]])
        combo.set_selected(names.index(self.scope))
        combo.connect("notify::selected", lambda w, _: self.change_scope(names[w.get_selected()]))
        line.append(combo)
        if self.scope == "all":
            toggle = Gtk.Switch(active=self.settings.get("mergeDevices", True), valign=Gtk.Align.CENTER)
            def change(w, _):
                self.settings["mergeDevices"] = w.get_active()
                self.save_ui()
                self.render()
            toggle.connect("notify::active", change)
            line.append(label("Merge matching apps and websites"))
            line.append(toggle)
        body.append(line)

    def report(self, body):
        self.device_controls(body)
        devices = self.devices()
        if not hasattr(self, "report_date"): self.report_date = dt.date.today()
        if self.page == "Today": day = dt.date.today().isoformat()
        else:
            nav = box(False)
            nav.append(button("‹", lambda: self.shift_day(-1)))
            nav.append(label(self.report_date.strftime("%A, %d %B %Y"), "heading"))
            nav.append(button("›", lambda: self.shift_day(1)))
            body.append(nav)
            day = self.report_date.isoformat()
        buckets = [b for b in self.buckets() if b["day"] == day]
        foreground = [b for b in buckets if b["kind"] == "app" and not b["system"]]
        total = sum(b["foreground"] for b in foreground)
        hours = [sum(b["foreground"] for b in foreground if b["hour"] == h) for h in range(24)]
        hero = box(False, 24)
        hero.add_css_class("hero")
        info = box(True, 4)
        info.append(label("FOREGROUND TIME", "eyebrow"))
        info.append(label(duration(total), "metric"))
        info.append(label("Combined device time" if self.scope == "all" and len(devices) > 1 else "Daily activity", "muted"))
        hero.append(info)
        chart = Gtk.DrawingArea(hexpand=True)
        chart.set_content_width(220)
        chart.set_content_height(100)
        def draw(_area, cr, width, height):
            gap = 3
            w = max(1, (width - 23 * gap) / 24)
            maximum = max(60, max(hours))
            for i, value in enumerate(hours):
                h = max(3, (height - 8) * value / maximum)
                cr.set_source_rgba(0.60, 0.49, 0.95, 0.9 if value else 0.20)
                cr.rectangle(i * (w + gap), height - h, w, h)
                cr.fill()
        chart.set_draw_func(draw)
        hero.append(chart)
        body.append(hero)
        columns = box(False, 16)
        columns.set_homogeneous(True)
        for kind, title in (("app", "Applications"), ("site", "Websites")):
            rows = self.aggregate(buckets, kind, visible=True)
            panel = card()
            panel.set_valign(Gtk.Align.START)
            panel.append(label(title, "heading"))
            if not rows: panel.append(label("No activity yet", "muted"))
            maximum = max((r["total"] for r in rows), default=1)
            for row in rows:
                panel.append(self.row(row, with_mode=False))
                progress = Gtk.ProgressBar()
                progress.set_fraction(min(1, row["total"] / maximum))
                panel.append(progress)
            columns.append(panel)
        body.append(columns)
        body.append(label("Website time is included in browser app time. Background times can overlap.", "muted"))

    def change_scope(self, scope):
        if scope != self.scope:
            self.scope = scope
            self.render()

    def shift_day(self, amount):
        target = self.report_date + dt.timedelta(days=amount)
        if target <= dt.date.today():
            self.report_date = target
            self.render()

    def aggregate(self, buckets, kind, visible=False):
        return aggregate_rows(buckets, kind, self.tracker.state,
            self.scope == "all" and self.settings.get("mergeDevices", True), visible)

    def row(self, row, with_mode):
        line = box(False, 12)
        icon = Gtk.Image(pixel_size=32)
        ids = list(row["ids"])
        if row["kind"] == "app":
            aliases = {"com.brave.Browser":"brave_brave.desktop", "com.openai.codex":"chatgpt.desktop",
                       "com.google.Chrome":"google-chrome.desktop", "com.spotify.client":"spotify.desktop",
                       "com.microsoft.VSCode":"code.desktop", "org.mozilla.firefox":"firefox.desktop"}
            ids += [aliases[i] for i in row["ids"] if i in aliases]
        for ident in ids:
            key = ("app:" if row["kind"] == "app" else "") + ident
            path = ROOT / "Icons" / (hashlib.sha256(key.lower().encode()).hexdigest() + ".png")
            if path.exists():
                icon.set_from_file(str(path))
                break
        else:
            if row["kind"] == "site": icon.set_from_icon_name("web-browser-symbolic")
            else:
                for ident in ids:
                    try:
                        app = Gio.DesktopAppInfo.new(ident)
                        if app and app.get_icon():
                            icon.set_from_gicon(app.get_icon())
                            break
                    except (TypeError, GLib.Error): pass
                else:
                    icon = label(row["name"][:1].upper(), "heading")
                    icon.set_size_request(32, 32)
                    icon.set_xalign(0.5)
        line.append(icon)
        info = expand(box(True, 2))
        title = label(row["name"])
        title.set_ellipsize(3)
        title.set_max_width_chars(32)
        title.set_tooltip_text(row["name"])
        info.append(title)
        info.append(label(("System · " if row["system"] else "") + duration(row["foreground"]) + " foreground · " +
                          duration(row["background"]) + " background", "muted"))
        line.append(info)
        if with_mode:
            modes = ["Foreground only", "Background only", "Both", "Excluded"]
            mode = row["mode"]
            if mode == "Mixed": modes.append(mode)
            picker = Gtk.DropDown.new_from_strings(modes)
            picker.set_selected(modes.index(mode) if mode in modes else 0)
            def changed(w, _):
                choice = modes[w.get_selected()]
                if choice == "Mixed": return
                for ident in row["ids"]: self.tracker.state["modes"][row["kind"] + ":" + ident] = choice
                self.tracker.save()
            picker.connect("notify::selected", changed)
            line.append(picker)
            if row["kind"] == "app":
                def classify():
                    for ident in row["ids"]: self.tracker.state["systemOverrides"][ident] = not row["system"]
                    self.tracker.save()
                    self.render()
                line.append(button("Mark user" if row["system"] else "Mark system", classify))
        else: line.append(label(duration(row["total"]), "muted"))
        return line

    def applications(self, body):
        body.append(label("Manage timing for applications and websites.", "muted"))
        self.device_controls(body)
        switches = box(False)
        for kind, title in (("app", "Applications"), ("site", "Websites")):
            switches.append(button(title, lambda k=kind: self.change_kind(k), "accent" if self.kind == kind else None))
        body.append(switches)
        search = Gtk.SearchEntry(placeholder_text="Search " + ("applications" if self.kind == "app" else "websites"))
        search.set_text(self.search)
        body.append(search)
        listbox = card()
        body.append(listbox)
        def fill():
            child = listbox.get_first_child()
            while child:
                nxt = child.get_next_sibling()
                listbox.remove(child)
                child = nxt
            buckets = self.buckets(include_installed=self.kind == "app")
            def matching(items):
                return [r for r in self.aggregate(items, self.kind)
                        if not (r["system"] and self.tracker.state["hideSystem"])
                        and self.search.lower() in r["name"].lower()]
            if self.scope == "all" and not self.settings.get("mergeDevices", True) and len(self.devices()) > 1:
                for ident, device in self.devices().items():
                    rows = matching([dict(b, _label="") for b in buckets if b["_device"] == ident])
                    if not rows: continue
                    section = Gtk.Expander(label="This Ubuntu PC" if ident == "local" else device["name"] + " · " + device["platform"])
                    section.set_expanded(bool(self.search) or ident in self.expanded_devices)
                    def expanded(w, _, key=ident):
                        if w.get_expanded(): self.expanded_devices.add(key)
                        else: self.expanded_devices.discard(key)
                    section.connect("notify::expanded", expanded)
                    content = box(True, 10)
                    for row in rows:
                        content.append(self.row(row, True))
                        content.append(Gtk.Separator())
                    section.set_child(content)
                    listbox.append(section)
            else:
                for row in matching(buckets):
                    listbox.append(self.row(row, True))
                    listbox.append(Gtk.Separator())
        def changed(w):
            self.search = w.get_text()
            fill()
        search.connect("search-changed", changed)
        fill()
        if self.kind == "app":
            toggle = Gtk.Switch(active=self.tracker.state["hideSystem"])
            toggle.connect("notify::active", lambda w, _: self.hide_system(w.get_active(), fill))
            line = box(False)
            line.append(label("Hide system applications"))
            line.append(toggle)
            body.append(line)

    def hide_system(self, active, fill):
        self.tracker.state["hideSystem"] = active
        self.tracker.save()
        fill()

    def change_kind(self, kind):
        self.kind, self.search = kind, ""
        self.render()

    def browsers(self, body):
        body.append(label("Connect Brave or Chrome to track website domains.", "muted"))
        panel = card()
        panel.append(label("Browser extension", "heading"))
        panel.append(label("Enable Developer mode in your browser's extensions page, then choose Load unpacked and select this folder.", "muted"))
        path = HERE / "browser-extension"
        panel.append(label(str(path), "muted"))
        panel.append(button("Open extension folder", lambda: Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)))
        body.append(panel)
        for name in ("Brave", "Chrome"):
            line = card()
            line.append(label(name, "heading"))
            state = self.tracker.browser.get(name)
            connected = state and __import__("time").monotonic() - state[0] < 150
            line.append(label("Connected" if connected else "Not connected", "muted"))
            body.append(line)

    def save_ui(self):
        private_write(ROOT / "ui.json", self.settings)

    def sync_page(self, body):
        body.append(label("Pair your Mac over your local network.", "muted"))
        panel = card()
        line = box(False)
        line.append(expand(label("Local sync server", "heading")))
        toggle = Gtk.Switch(active=bool(self.server.server))
        toggle.connect("notify::active", self.toggle_server)
        line.append(toggle)
        panel.append(line)
        self.sync_host = Gtk.Entry(text=self.settings.get("host", local_address()))
        self.sync_host.set_placeholder_text("Ubuntu LAN address")
        panel.append(label("Ubuntu network address", "muted"))
        panel.append(self.sync_host)
        panel.append(button("Save address", self.save_address))
        if self.server.server:
            code = self.server.pairing_code(self.settings.get("host", local_address()))
            def copy():
                Gdk.Display.get_default().get_clipboard().set(code)
            panel.append(button("Copy pairing code", copy, "accent"))
            panel.append(label("Paste the code into TempoLens → Settings on your Mac.", "muted"))
            panel.append(button("Reset pairing code", self.reset_pairing))
            panel.append(label("Resetting requires paired Macs to pair again.", "muted"))
        else: panel.append(label("Turn on the server to generate a pairing code.", "muted"))
        if self.settings.get("syncError"): panel.append(label(self.settings["syncError"], "muted"))
        body.append(panel)
        body.append(label("Devices received", "heading"))
        if not self.server.peers: body.append(label("No paired devices yet.", "muted"))
        for ident, peer in list(self.server.peers.items()):
            row = box(False)
            row.append(expand(label(peer["name"] + " · " + peer["platform"])))
            row.append(button("Forget", lambda i=ident: self.forget_peer(i)))
            body.append(row)

    def reset_pairing(self):
        self.server.rotate_token()
        self.render()

    def forget_peer(self, ident):
        self.server.forget(ident)
        self.render()

    def toggle_server(self, switch, _):
        try:
            if switch.get_active(): self.server.start()
            else: self.server.stop()
            self.settings["syncEnabled"] = bool(self.server.server)
            self.settings.pop("syncError", None)
        except (OSError, subprocess.SubprocessError) as e:
            self.settings["syncError"] = str(e)
            self.settings["syncEnabled"] = False
            GLib.idle_add(self.render)
            return
        self.save_ui()
        GLib.idle_add(self.render)

    def save_address(self):
        value = self.sync_host.get_text().strip()
        if value and all(c.isalnum() or c in ".-" for c in value):
            self.settings["host"] = value
            self.save_ui()
            self.render()

    def settings_page(self, body):
        panel = card()
        panel.append(label("Appearance", "heading"))
        themes = ["System", "Light", "Dark"]
        choice = Gtk.DropDown.new_from_strings(themes)
        choice.set_selected(themes.index(self.theme) if self.theme in themes else 0)
        def changed(w, _):
            self.theme = themes[w.get_selected()]
            self.settings["theme"] = self.theme
            self.apply_theme()
            self.save_ui()
        choice.connect("notify::selected", changed)
        panel.append(choice)
        line = box(False)
        line.append(expand(label("Pause tracking")))
        pause = Gtk.Switch(active=self.tracker.state["paused"])
        def paused(w, _):
            self.tracker.state["paused"] = w.get_active()
            self.tracker.save()
        pause.connect("notify::active", paused)
        line.append(pause)
        panel.append(line)
        idle_values = [60, 300, 600, 900]
        idle_choice = Gtk.DropDown.new_from_strings(["1 minute", "5 minutes", "10 minutes", "15 minutes"])
        current = self.tracker.state["idleSeconds"]
        idle_choice.set_selected(idle_values.index(current) if current in idle_values else 1)
        def change_idle(w, _):
            self.tracker.state["idleSeconds"] = idle_values[w.get_selected()]
            self.tracker.save()
        idle_choice.connect("notify::selected", change_idle)
        panel.append(label("Mark idle after", "muted"))
        panel.append(idle_choice)
        panel.append(label("Tracking continues when you close the window.", "muted"))
        body.append(panel)
        status = card()
        status.append(label("GNOME activity bridge", "heading"))
        status.append(label("Connected" if self.tracker.bridge else "Unavailable. Enable the TempoLens Activity Bridge GNOME extension.", "muted"))
        status.append(label("Focused app: " + self.tracker.focus, "muted"))
        status.append(label("Screen locked" if self.tracker.locked else "Idle" if self.tracker.idle else "Active", "muted"))
        status.append(button("Stop TempoLens", self.stop))
        body.append(status)

    def toggle_pause(self):
        self.tracker.state["paused"] = not self.tracker.state["paused"]
        self.tracker.save()

    def stop(self):
        self.tracker.save()
        self.server.stop()
        self.release()
        self.quit()

app = TempoApp()
sys.exit(app.run(sys.argv))
