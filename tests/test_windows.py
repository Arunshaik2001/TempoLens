import datetime as dt
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


@unittest.skipUnless(sys.platform == "win32", "Windows collector")
class WindowsTests(unittest.TestCase):
    def setUp(self):
        folder = Path(__file__).resolve().parents[1] / "apps/windows"
        spec = importlib.util.spec_from_file_location("windows_tracker", folder / "tracker.py")
        module = importlib.util.module_from_spec(spec)
        sys.path.append(str(folder.parent / "ubuntu"))
        from browser_activity import BROWSER_IDS
        self.enterContext(patch.dict(BROWSER_IDS))
        spec.loader.exec_module(module)
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        module.Tracker.root = root
        self.t = module.Tracker()
        self.t.activity = dict(focused="chrome.exe", apps=[
            dict(id="chrome.exe", name="Google Chrome"), dict(id="code.exe", name="Visual Studio Code")])
        self.t.last_wall = dt.datetime(2026, 2, 1, 23, 59, 58).timestamp()
        self.t.last = 100

    def test_midnight_and_web_overlap(self):
        self.t.browser[("Chrome","test")] = (100, dict(tabs=[dict(domain="example.test",selected=True)]))
        self.t.checkpoint(104, self.t.last_wall+4, self.t.last_wall)
        rows = list(self.t.snapshot()["buckets"].values())
        self.assertEqual(len(rows), 6)
        self.assertEqual(sum(r["foreground"] for r in rows if r["kind"]=="app"), 4)
        self.assertEqual(sum(r["foreground"] for r in rows if r["kind"]=="site"), 4)
        self.assertEqual(sum(r["background"] for r in rows), 4)

    def test_paused_locked_clock(self):
        self.t.state["paused"] = True
        self.t.checkpoint(103,self.t.last_wall+3,None)
        self.t.state["paused"] = False
        self.t.locked = True
        self.t.checkpoint(103,self.t.last_wall+3,None)
        self.t.locked = False
        self.t.checkpoint(103,self.t.last_wall+300,None)
        self.assertFalse(self.t.state["buckets"])
