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
from sync import private_write
from browser_activity import BROWSER_IDS, remember, active_sites

class ActivityCore:
    def __init__(self):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        (self.root / "Inbox").mkdir(exist_ok=True, mode=0o700)
        (self.root / "Icons").mkdir(exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.file = self.root / "history.json"
        self.state = {"buckets": {}, "modes": {}, "systemOverrides": {}, "paused": False,
                      "hideSystem": True, "idleSeconds": 300}
        if self.file.exists():
            self.state.update(json.loads(self.file.read_text(encoding="utf-8")))
        id_file = self.root / "device.json"
        if id_file.exists():
            self.id = json.loads(id_file.read_text())["id"]
        else:
            self.id = str(uuid.uuid4())
            private_write(id_file, {"id": self.id})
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
    def save(self):
        with self.lock:
            private_write(self.file, self.state)
            self.dirty = False
            self.last_save = time.monotonic()

    def snapshot(self, include_icons=False):
        with self.lock:
            result = {"id": self.id, "name": socket.gethostname(), "platform": self.platform,
                      "buckets": {key: dict(bucket, browserTimes=deepcopy(bucket["browserTimes"])) if "browserTimes" in bucket else dict(bucket)
                                  for key, bucket in self.state["buckets"].items()},
                      "inventory": list(self.inventory)}
        if include_icons:
            icons = {}
            domains = {b["id"] if b["kind"] == "site" else "app:" + b["id"]
                       for b in result["buckets"].values() if b["kind"] in ("site", "app")}
            domains.update("app:" + app["id"] for app in result["inventory"])
            for domain in sorted(domains, key=lambda d: (d.startswith("app:"), d)):
                path = self.root / "Icons" / (hashlib.sha256(domain.lower().encode()).hexdigest() + ".png")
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
        inboxes = [self.root / "Inbox"]
        inboxes.extend(self.extra_inboxes())
        for p in (f for folder in inboxes for f in folder.glob("*.json")):
            try:
                report = json.loads(p.read_text())
                if report.get("type") == "snapshot" and report.get("browser") in BROWSER_IDS:
                    remember(self.browser, report, time.monotonic() - max(0, time.time() - p.stat().st_mtime))
                    for tab in report.get("tabs", []):
                        if tab.get("icon"):
                            data = base64.b64decode(tab["icon"], validate=True)
                            if data.startswith(bytes.fromhex("89504e470d0a1a0a")) and len(data) <= 16384:
                                target = self.root / "Icons" / (hashlib.sha256(tab["domain"].lower().encode()).hexdigest() + ".png")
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
                        system = self.state["systemOverrides"].get(ident, ident in self.system)
                        self.add("app", ident, app["name"], system, foreground, seconds, stamp, cursor)
                    sites = active_sites(self.browser, apps, focused, now - (wall - midpoint))
                    for domain, sources in sites.items():
                        if not active:
                            sources = {name: front for name, front in sources.items() if not front}
                        if sources:
                            self.add("site", domain, domain, False, any(sources.values()), seconds, stamp, cursor, sources)
                    cursor = end
