import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import sys
import time
import psutil

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent / "ubuntu"))
from activity_core import ActivityCore
from browser_activity import BROWSER_IDS

ROOT = Path(os.environ["LOCALAPPDATA"]) / "TempoLens"
BROWSERS = {"Chrome":"chrome.exe", "Brave":"brave.exe", "Firefox":"firefox.exe"}
NAMES = {"chrome.exe":"Google Chrome", "code.exe":"Visual Studio Code",
         "msedge.exe":"Microsoft Edge", "explorer.exe":"File Explorer",
         "chatgpt.exe":"ChatGPT", "winword.exe":"Microsoft Word"}
BROWSER_IDS["Chrome"] = ("chrome.exe",)
user = c.windll.user32
user.GetForegroundWindow.restype = w.HWND
user.OpenInputDesktop.restype = w.HANDLE
user.CloseDesktop.argtypes = [w.HANDLE]
callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
user.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
user.IsWindowVisible.argtypes = [w.HWND]
user.GetWindow.argtypes = [w.HWND, w.UINT]
user.GetWindow.restype = w.HWND


def label(ident):
    return NAMES.get(ident, Path(ident).stem.capitalize())


def sample():
    desktop = user.OpenInputDesktop(0, False, 1)
    if not desktop:
        return None
    user.CloseDesktop(desktop)
    front = user.GetForegroundWindow()
    processes = {}

    @callback
    def visit(hwnd, _):
        if hwnd != front and (not user.IsWindowVisible(hwnd) or user.GetWindow(hwnd, 4)):
            return True
        pid = w.DWORD()
        user.GetWindowThreadProcessId(hwnd, c.byref(pid))
        if pid.value and pid.value != os.getpid():
            processes[pid.value] = processes.get(pid.value, False) or hwnd == front
        return True

    user.EnumWindows(visit, 0)
    paths, focused = {}, ""
    for pid, active in processes.items():
        try:
            path = Path(psutil.Process(pid).exe())
        except (psutil.Error, OSError):
            continue
        ident = path.name.lower()
        if ident == "lockapp.exe" and active:
            return None
        if not ident or ident in ("dwm.exe", "sihost.exe", "lockapp.exe"):
            continue
        paths[ident] = path
        if active:
            focused = ident
    info = (w.DWORD * 2)(8, 0)
    if not user.GetLastInputInfo(c.byref(info)):
        return None
    idle = ((c.windll.kernel32.GetTickCount() - info[1]) & 0xffffffff) / 1000
    return paths, focused, idle


class Tracker(ActivityCore):
    root, platform = ROOT, "Windows"
    system = {"explorer.exe", "searchhost.exe", "applicationframehost.exe",
              "shellexperiencehost.exe", "startmenuexperiencehost.exe", "textinputhost.exe"}

    def __init__(self):
        super().__init__()
        self.paths = {}
        self.inventory = []
        self.focus = ""
        for b in self.state["buckets"].values():
            if b["kind"] == "app":
                b["name"] = label(b["id"])
        self.save()

    def extra_inboxes(self):
        return []

    def tick(self, reading):
        now, wall = time.monotonic(), time.time()
        if reading is None:
            self.activity = None
            self.locked = True
            self.browser.clear()
        else:
            paths, focused, idle = reading
            newest = wall - idle
            if 0 < wall - self.last_wall < 20:
                self.checkpoint(now, wall, newest)
            self.locked = False
            self.last_input = newest
            self.idle = idle >= self.state["idleSeconds"]
            self.paths.update(paths)
            self.inventory = [dict(id=i, name=label(i), system=i in self.system) for i in self.paths]
            apps = [a for a in self.inventory if a["id"] in paths]
            self.activity = dict(apps=apps, focused=focused)
            self.focus = label(focused) if focused else "Desktop"
        self.last, self.last_wall = now, wall
        self.drain()
        # A browser may keep background processes alive after the last window closes.
        if reading is not None:
            for key in list(self.browser):
                if BROWSERS.get(key[0]) not in paths:
                    del self.browser[key]
        if now - self.last_heartbeat > 15:
            (self.root / "heartbeat").touch()
            self.last_heartbeat = now
        if self.dirty and now - self.last_save >= 30:
            self.save()
