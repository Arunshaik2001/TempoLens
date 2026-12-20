import base64
from copy import deepcopy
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
from browser_activity import BROWSER_IDS, remember, active_sites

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
        self.activity = None
        self.last_input = None
        self.events = False
        self.dirty = False
        self.last_save = time.monotonic()
        self.last_inventory = self.last_save
        self.last_heartbeat = float('-inf')
        self.pending = 0
        self.monitors = []
        self.icon_attempts = set()
        self.sync_icon_cache = {}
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
            self.dirty = False
            self.last_save = time.monotonic()

    @staticmethod
    def on_battery():
        try:
            for supply in Path("/sys/class/power_supply").iterdir():
                if (supply / "type").read_text().strip() == "Battery":
                    if (supply / "status").read_text().strip() == "Discharging":
                        return True
        except OSError:
            pass
        return False

    def install_watchers(self):
        self.signal_id = self.bus.signal_subscribe(
            "org.gnome.Shell", "local.tempolens.Activity", "ActivityChanged",
            "/local/tempolens/Activity", None, Gio.DBusSignalFlags.NONE,
            lambda *args: self.schedule_check(), None)
        self.lock_signal = self.bus.signal_subscribe(
            "org.gnome.ScreenSaver", "org.gnome.ScreenSaver", "ActiveChanged",
            "/org/gnome/ScreenSaver", None, Gio.DBusSignalFlags.NONE,
            lambda *args: self.schedule_check(), None)
        self.app_monitor = Gio.AppInfoMonitor.get()
        self.app_monitor.connect("changed", lambda *_: self.refresh_inventory())
        self.watch_inboxes()

    def watch_inboxes(self):
        folders = [ROOT / "Inbox", Path.home() / "snap/brave/common/tempolens/Inbox"]
        if not hasattr(self, "watched"):
            self.watched = set()
        for folder in folders:
            if folder in self.watched or not folder.is_dir(): continue
            try:
                monitor = Gio.File.new_for_path(str(folder)).monitor_directory(Gio.FileMonitorFlags.NONE, None)
                monitor.connect("changed", lambda *_: self.schedule_check())
                self.monitors.append(monitor)
                self.watched.add(folder)
            except GLib.Error:
                pass

    def schedule_check(self):
        if not self.pending:
            self.pending = GLib.timeout_add(150, self.check_pending)

    def check_pending(self):
        self.pending = 0
        self.tick()
        return GLib.SOURCE_REMOVE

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
                      "buckets": {key: dict(bucket, browserTimes=deepcopy(bucket["browserTimes"])) if "browserTimes" in bucket else dict(bucket)
                                  for key, bucket in self.state["buckets"].items()},
                      "inventory": list(self.inventory)}
        if include_icons:
            icons = {}
            domains = {b["id"] if b["kind"] == "site" else "app:" + b["id"]
                       for b in result["buckets"].values() if b["kind"] in ("site", "app")}
            domains.update("app:" + app["id"] for app in result["inventory"])
            for domain in sorted(domains, key=lambda d: (d.startswith("app:"), d)):
                path = ROOT / "Icons" / (hashlib.sha256(domain.lower().encode()).hexdigest() + ".png")
                try:
                    stat = path.stat()
                    if stat.st_size > 16384: continue
                    signature = (stat.st_mtime_ns, stat.st_size)
                    cached = self.sync_icon_cache.get(path)
                    if cached is None or cached[0] != signature:
                        cached = (signature, base64.b64encode(path.read_bytes()).decode())
                        self.sync_icon_cache[path] = cached
                    icons[domain] = cached[1]
                except OSError:
                    continue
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
                    remember(self.browser, report, time.monotonic() - max(0, time.time() - p.stat().st_mtime))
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

    def add(self, kind, ident, name, system, foreground, seconds, stamp, start=None, sources=None):
        day = stamp.strftime("%Y-%m-%d")
        key = f"{day}|{stamp.hour}|{kind}|{ident}"
        if sources: key += "|browsers"
        b = self.state["buckets"].setdefault(key, {"day": day, "hour": stamp.hour, "kind": kind,
            "id": ident, "name": name, "system": system, "foreground": 0, "background": 0})
        b["foreground" if foreground else "background"] += seconds
        for browser, front in (sources or {}).items():
            times = b.setdefault("browserTimes", {}).setdefault(browser, {"foreground": 0, "background": 0})
            times["foreground" if front else "background"] += seconds
        if kind in ("app", "site") and start is not None:
            spans = b.get("spans") or []
            b["spans"] = spans
            end = start + seconds
            if spans and spans[-1]["foreground"] == foreground and abs(spans[-1]["end"] - start) < 0.001:
                spans[-1]["end"] = end
            else:
                spans.append(dict(start=start, end=end, foreground=foreground))
        self.dirty = True

    def checkpoint(self, now, wall, newest_input):
        elapsed = now - self.last
        wall_elapsed = wall - self.last_wall
        start = self.last_wall
        # Never charge sleep, clock changes or long interruptions to an app.
        if (not self.activity or self.state["paused"] or self.locked
                or elapsed <= 0 or elapsed > 90 or abs(wall_elapsed - elapsed) > 3):
            return
        focused = self.activity.get("focused", "")
        apps = self.activity.get("apps", [])
        boundaries = [start, wall]
        for input_time in (self.last_input, newest_input):
            if input_time is not None:
                boundaries.extend(t for t in (input_time, input_time + self.state["idleSeconds"])
                                  if start < t < wall)
        for seen, _ in self.browser.values():
            expiry = wall - (now - seen) + 150
            if start < expiry < wall: boundaries.append(expiry)
        boundaries = sorted(set(boundaries))
        with self.lock:
            for left, right in zip(boundaries, boundaries[1:]):
                cursor = left
                while cursor < right:
                    stamp = dt.datetime.fromtimestamp(cursor)
                    end = min(right, cursor + 3600 - stamp.minute * 60 - stamp.second - stamp.microsecond / 1e6)
                    seconds = end - cursor
                    if seconds <= 0: break
                    midpoint = cursor + seconds / 2
                    last_input = newest_input if newest_input is not None and newest_input <= midpoint else self.last_input
                    active = last_input is None or midpoint - last_input < self.state["idleSeconds"]
                    for app in apps:
                        ident = app["id"]
                        if ident in ("tempolens.desktop", "local.tempolens.Desktop", "org.gnome.Shell.desktop"): continue
                        foreground = ident == focused
                        if foreground and not active: continue
                        system = self.state["systemOverrides"].get(ident, ident in SYSTEM)
                        self.add("app", ident, app["name"], system, foreground, seconds, stamp, cursor)
                    sites = active_sites(self.browser, apps, focused, now - (wall - midpoint))
                    for domain, sources in sites.items():
                        if not active:
                            sources = {name: front for name, front in sources.items() if not front}
                        if sources:
                            self.add("site", domain, domain, False, any(sources.values()), seconds, stamp, cursor, sources)
                    cursor = end

    def tick(self):
        now, wall = time.monotonic(), time.time()
        try:
            idle_ms = self.call("org.gnome.Mutter.IdleMonitor", "/org/gnome/Mutter/IdleMonitor/Core",
                                "org.gnome.Mutter.IdleMonitor", "GetIdletime")
            newest_input = wall - idle_ms / 1000
        except GLib.Error:
            newest_input = self.last_input
        self.checkpoint(now, wall, newest_input)
        self.last, self.last_wall, self.last_input = now, wall, newest_input
        try:
            self.locked = bool(self.call("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver",
                                         "org.gnome.ScreenSaver", "GetActive"))
        except GLib.Error:
            # Keep the last known lock state until the service returns.
            pass
        self.idle = newest_input is not None and wall - newest_input >= self.state["idleSeconds"]
        try:
            self.activity = json.loads(self.call("org.gnome.Shell", "/local/tempolens/Activity",
                                                 "local.tempolens.Activity", "GetActivity"))
            self.bridge = True
            self.events = bool(self.activity.get("events"))
            focused = self.activity.get("focused", "")
            self.focus = next((a["name"] for a in self.activity.get("apps", []) if a["id"] == focused),
                              "No focused application")
            for app in self.activity.get("apps", []):
                if app["id"] not in self.icon_attempts:
                    self.cache_app_icon(app["id"], app["name"])
        except (GLib.Error, ValueError):
            self.activity = None
            self.bridge = self.events = False
            self.focus = "GNOME bridge unavailable"
        self.drain()
        self.browser = {k: v for k, v in self.browser.items() if now - v[0] < 150}
        if now - self.last_heartbeat >= 30:
            for root in (ROOT, Path.home() / "snap/brave/common/tempolens"):
                try:
                    if root.is_dir(): (root / "heartbeat").touch()
                except OSError:
                    pass
            self.last_heartbeat = now
            self.watch_inboxes()
        if now - self.last_inventory >= 300:
            self.refresh_inventory()
            self.last_inventory = now
        for _ in range(min(2, len(self.icon_queue))):
            self.cache_app_icon(self.icon_queue.pop(0))
        if self.dirty and now - self.last_save >= (60 if self.on_battery() else 30):
            self.save()
        return True
