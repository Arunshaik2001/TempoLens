import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "apps/ubuntu"), str(ROOT / "shared")]
from browser_activity import remember, active_sites, project
from grouping import aggregate_rows
from extension_ids import register_firefox
from package_browser import build
import weekly


def report(name, profile, domain, selected=True, paused=False):
    return dict(browser=name, profile=profile, paused=paused,
                tabs=[dict(domain=domain, selected=selected)])


class BrowserActivity(unittest.TestCase):
    def test_profiles_focus_pause_and_expiry(self):
        states = {}
        apps = [dict(id="firefox_firefox.desktop"), dict(id="brave-browser.desktop")]
        remember(states, report("Firefox", "a", "a.org"), 10)
        remember(states, report("Firefox", "b", "b.org"), 20)
        remember(states, report("Firefox", "b", "obsolete.org"), 19)
        remember(states, report("Brave", "a", "b.org"), 20)
        def current(t):
            return active_sites(states, apps, apps[0]["id"], t)
        self.assertEqual(current(30), {"a.org": {"Firefox": False},
                                      "b.org": {"Brave": False, "Firefox": True}})
        remember(states, report("Firefox", "a", "a.org", False, True), 31)
        self.assertNotIn("a.org", current(32))
        self.assertEqual(current(171), {})
        self.assertEqual(active_sites(states, [], "", 32), {})

    def test_same_domain_and_legacy(self):
        states = {}
        for profile in ("a", "b"):
            remember(states, report("Chrome", profile, "same.org", profile == "a"), 1)
        self.assertEqual(active_sites(states, [dict(id="google-chrome")], "google-chrome", 2),
                         {"same.org": {"Chrome": True}})
        row = dict(day="2026-12-14", hour=1, kind="site", name="same.org", id="same.org",
                   system=False, foreground=60, background=0)
        self.assertEqual(project(row, False)[0]["_browser"], "Unknown browser")
        row["browserTimes"] = {"Chrome": dict(foreground=60, background=0),
                               "Firefox": dict(foreground=0, background=60)}
        for merge, count in [(True, 1), (False, 2)]:
            rows = project(row, merge)
            week = weekly.aggregate(rows, dt.date(2026, 12, 14), time_mode="both")
            self.assertEqual(week["total"], 0)
            self.assertEqual(len(week["sites"]), count)
            state = dict(systemOverrides={}, hideSystem=True, modes={})
            devices = rows + [dict(b, _device="remote") for b in rows]
            for combine in (True, False):
                ranked = aggregate_rows(devices, "site", state, combine, True, "both")
                self.assertEqual(len(ranked), count if combine else count * 2)
                self.assertEqual(sum(r["total"] for r in ranked), 120 * count)

    def test_packages(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            build("firefox", root / "firefox.zip")
            build("safari", root / "safari")
            register_firefox(root, root / "native-host.py")
            host = json.loads((root / ".mozilla/native-messaging-hosts/com.tempolens.host.json").read_text())
            with zipfile.ZipFile(root / "firefox.zip") as archive:
                addon = json.loads(archive.read("manifest.json"))
            self.assertEqual(host["allowed_extensions"], [addon["browser_specific_settings"]["gecko"]["id"]])
            for manifest in [addon, json.loads((root / "safari/manifest.json").read_text())]:
                self.assertNotIn("key", manifest)
                self.assertIn("nativeMessaging", manifest["permissions"])
                self.assertEqual(manifest["background"]["scripts"], ["worker.js"])
