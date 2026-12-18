import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import socket
import threading
import time
import uuid

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib
from sync import private_write

ROOT = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "tempolens"
SYSTEM = {"org.gnome.Nautilus.desktop", "org.gnome.Settings.desktop", "org.gnome.Shell.Extensions.desktop",
          "org.gnome.SystemMonitor.desktop", "org.gnome.Software.desktop", "org.gnome.Terminal.desktop"}
BROWSER_IDS = {"Brave": ("brave",), "Chrome": ("google-chrome", "com.google.chrome")}

class Tracker:
    def __init__(self):
        ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
        (ROOT / "Inbox").mkdir(exist_ok=True, mode=0o700)
        (ROOT / "Icons").mkdir(exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.file = ROOT / "history.json"
        self.state = {"buckets": {}, "modes": {}, "systemOverrides": {}, "paused": False,
                      "hideSystem": True, "idleSeconds": 300}
        if self.file.exists():
            self.state.update(json.loads(self.file.read_text()))
        id_file = ROOT / "device.json"
        if id_file.exists():
            self.id = json.loads(id_file.read_text())["id"]
        else:
            self.id = str(uuid.uuid4())
            private_write(id_file, {"id": self.id})
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.last = time.monotonic()
        self.last_wall = time.time()
        self.browser = {}
        self.peers = {}
        self.focus = "Waiting for GNOME bridge"
        self.bridge = False
        self.locked = False
        self.idle = False
        self.ticks = 0
        self.icon_attempts = set()
        self.inventory = []
        self.icon_queue = []
        self.refresh_inventory()
        for bucket in self.state["buckets"].values():
            if bucket["kind"] == "app" and bucket["name"] == "local.tempolens.Desktop":
                self.cache_app_icon(bucket["id"], bucket["name"])

    def call(self, dest, path, iface, method):
        return self.bus.call_sync(dest, path, iface, method, None, None,
                                  Gio.DBusCallFlags.NO_AUTO_START, 300, None).unpack()[0]

    def save(self):
        with self.lock:
            private_write(self.file, self.state)

    def refresh_inventory(self):
        apps = {}
        for app in Gio.AppInfo.get_all():
            ident = app.get_id()
            if not ident or not ident.endswith(".desktop") or not app.should_show(): continue
            apps[ident] = {"id": ident, "name": app.get_display_name() or app.get_name(),
                           "system": ident in SYSTEM}
        self.inventory = sorted(apps.values(), key=lambda a: a["name"].casefold())
        self.icon_queue = [a["id"] for a in self.inventory if a["id"] not in self.icon_attempts]

    def cache_app_icon(self, ident, name=""):
        if ident in self.icon_attempts: return
        self.icon_attempts.add(ident)
        key = "app:" + ident
        path = ROOT / "Icons" / (hashlib.sha256(key.lower().encode()).hexdigest() + ".png")
        if path.exists(): return
        try:
            from gi.repository import Gtk, Gdk, GdkPixbuf
            try:
                app = Gio.DesktopAppInfo.new("tempolens.desktop" if name == "local.tempolens.Desktop" else ident)
            except TypeError:
                app = next((a for a in Gio.AppInfo.get_all() if a.get_name().casefold() == name.casefold()), None)
            if not app or not app.get_icon(): return
            theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
            paintable = theme.lookup_by_gicon(app.get_icon(), 48, 1, Gtk.TextDirection.NONE, Gtk.IconLookupFlags(0))
            file = paintable.get_file() if paintable else None
            if not file or not file.get_path(): return
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(file.get_path(), 48, 48, True)
            ok, data = pixbuf.save_to_bufferv("png", [], [])
            if ok and len(data) <= 16384: path.write_bytes(data)
        except (TypeError, GLib.Error, AttributeError, OSError):
            pass

    def snapshot(self, include_icons=False):
        with self.lock:
            result = {"id": self.id, "name": socket.gethostname(), "platform": "Ubuntu",
                      "buckets": json.loads(json.dumps(self.state["buckets"])), "inventory": list(self.inventory)}
        if include_icons:
            icons = {}
            domains = {b["id"] if b["kind"] == "site" else "app:" + b["id"]
                       for b in result["buckets"].values() if b["kind"] in ("site", "app")}
            domains.update("app:" + app["id"] for app in result["inventory"])
            for domain in sorted(domains, key=lambda d: (d.startswith("app:"), d))[:300]:
                path = ROOT / "Icons" / (hashlib.sha256(domain.lower().encode()).hexdigest() + ".png")
                if path.exists() and path.stat().st_size <= 16384:
                    icons[domain] = base64.b64encode(path.read_bytes()).decode()
            result["icons"] = icons
        return result

    def drain(self):
        inboxes = [ROOT / "Inbox"]
        snap = Path.home() / "snap/brave/common/tempolens"
        try:
            if snap.is_dir():
                (snap / "heartbeat").touch()
                inboxes.append(snap / "Inbox")
        except OSError:
            pass
        for p in (f for folder in inboxes for f in folder.glob("*.json")):
            try:
                report = json.loads(p.read_text())
                if report.get("type") == "snapshot" and report.get("browser") in BROWSER_IDS:
                    self.browser[report["browser"]] = (time.monotonic(), report)
                    for tab in report.get("tabs", []):
                        if tab.get("icon"):
                            data = base64.b64decode(tab["icon"], validate=True)
                            if data.startswith(bytes.fromhex("89504e470d0a1a0a")) and len(data) <= 16384:
                                target = ROOT / "Icons" / (hashlib.sha256(tab["domain"].lower().encode()).hexdigest() + ".png")
                                if not target.exists() or target.read_bytes() != data:
                                    temp = target.with_suffix("." + uuid.uuid4().hex + ".tmp")
                                    temp.write_bytes(data)
                                    temp.replace(target)
            except (ValueError, KeyError, OSError, TypeError):
                pass
            finally:
                p.unlink(missing_ok=True)

    def add(self, kind, ident, name, system, foreground, seconds, stamp):
        day = stamp.strftime("%Y-%m-%d")
        key = f"{day}|{stamp.hour}|{kind}|{ident}"
        b = self.state["buckets"].setdefault(key, {"day": day, "hour": stamp.hour, "kind": kind,
            "id": ident, "name": name, "system": system, "foreground": 0, "background": 0})
        b["foreground" if foreground else "background"] += seconds

    def tick(self):
        (ROOT / "heartbeat").touch()
        self.drain()
        now, wall = time.monotonic(), time.time()
        elapsed = now - self.last
        start_wall = self.last_wall
        self.last, self.last_wall = now, wall
        self.ticks += 1
        if self.ticks % 30 == 0: self.refresh_inventory()
        for _ in range(min(5, len(self.icon_queue))):
            self.cache_app_icon(self.icon_queue.pop(0))
        try:
            info = json.loads(self.call("org.gnome.Shell", "/local/tempolens/Activity",
                                        "local.tempolens.Activity", "GetActivity"))
            self.bridge = True
        except (GLib.Error, ValueError):
            self.bridge = False
            self.focus = "GNOME bridge unavailable"
            if self.ticks % 5 == 0: self.save()
            return True
        try:
            self.locked = bool(self.call("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver",
                                         "org.gnome.ScreenSaver", "GetActive"))
        except GLib.Error:
            # The shell bridge may be unavailable on a locked session.
            self.locked = False
        try:
            idle_ms = self.call("org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core",
                                "org.gnome.Mutter.IdleMonitor", "GetIdletime")
            self.idle = idle_ms / 1000 >= self.state["idleSeconds"]
        except GLib.Error:
            self.idle = False
        focused = info.get("focused", "")
        apps = info.get("apps", [])
        self.focus = next((a["name"] for a in apps if a["id"] == focused), "No focused application")
        if not self.state["paused"] and not self.locked and 0 < elapsed <= 6:
            with self.lock:
                cursor = start_wall
                while cursor < wall:
                    stamp = dt.datetime.fromtimestamp(cursor)
                    end = min(wall, cursor + 3600 - stamp.minute * 60 - stamp.second - stamp.microsecond / 1e6)
                    seconds = end - cursor
                    if seconds <= 0: break
                    for app in apps:
                        ident = app["id"]
                        if ident in ("tempolens.desktop", "local.tempolens.Desktop", "org.gnome.Shell.desktop"): continue
                        self.cache_app_icon(ident, app["name"])
                        foreground = ident == focused
                        if foreground and self.idle: continue
                        system = self.state["systemOverrides"].get(ident, ident in SYSTEM)
                        self.add("app", ident, app["name"], system, foreground, seconds, stamp)
                    sites = {}
                    for browser, (seen, report) in self.browser.items():
                        if now - seen >= 150 or report.get("paused"): continue
                        matches = any(any(part in a["id"].lower() for part in BROWSER_IDS[browser]) for a in apps)
                        if not matches: continue
                        front_browser = any(part in focused.lower() for part in BROWSER_IDS[browser])
                        for tab in report.get("tabs", []):
                            domain = tab.get("domain", "")
                            if domain:
                                sites[domain] = sites.get(domain, False) or (front_browser and tab.get("selected", False))
                    for domain, foreground in sites.items():
                        if foreground and self.idle: continue
                        self.add("site", domain, domain, False, foreground, seconds, stamp)
                    cursor = end
        if self.ticks % 5 == 0: self.save()
        return True
