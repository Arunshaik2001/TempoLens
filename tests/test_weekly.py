import datetime as dt
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/ubuntu"))
import weekly

class WeeklyTests(unittest.TestCase):
    def test_totals_do_not_include_sites_or_background(self):
        base = dict(day="2026-12-14", hour=0, id="browser", name="Browser", system=False, foreground=120, background=900)
        rows = [dict(base, kind="app"), dict(base, kind="site", id="example.com"),
                dict(base, kind="app", id="system", system=True),
                dict(base, kind="site", id="https://example.com/private"),
                dict(base, kind="app", day="2026-12-21")]
        r = weekly.aggregate(rows, dt.date(2026, 12, 14))
        self.assertEqual(r["total"], 120)
        self.assertEqual(r["sites"], [["example.com", 120]])
        self.assertEqual(r["apps"], [["Browser", 120]])

    def test_schedule_and_duplicate(self):
        monday = dt.date(2026, 12, 21)
        self.assertEqual(weekly.due(monday, None, True, True), dt.date(2026, 12, 14))
        self.assertIsNone(weekly.due(monday, "2026-12-14", True, True))
        self.assertIsNone(weekly.due(monday, None, False, True))
        self.assertIsNone(weekly.due(monday, None, True, False))
        self.assertEqual(weekly.due(monday + dt.timedelta(days=3), None, True, True), dt.date(2026, 12, 14))

if __name__ == "__main__": unittest.main()
