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

from activity_core import ActivityCore

class Tracker(ActivityCore):
    root, system, platform = ROOT, SYSTEM, "Ubuntu"

    def __init__(self):
        super().__init__()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.inventory = []
        self.icon_queue = []
        self.refresh_inventory()
        for bucket in self.state["buckets"].values():
            if bucket["kind"] == "app" and bucket["name"] == "local.tempolens.Desktop":
                self.cache_app_icon(bucket["id"], bucket["name"])

    def call(self, dest, path, iface, method):
        return self.bus.call_sync(dest, path, iface, method, None, None,
                                  Gio.DBusCallFlags.NO_AUTO_START, 300, None).unpack()[0]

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

    def extra_inboxes(self):
        inboxes = []
        snap = Path.home() / "snap/brave/common/tempolens"
        try:
            if snap.is_dir():
                (snap / "heartbeat").touch()
                inboxes.append(snap / "Inbox")
        except OSError:
            pass
        return inboxes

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
