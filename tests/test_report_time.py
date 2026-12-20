import datetime as dt
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/ubuntu"))
import weekly
from grouping import aggregate_rows


class ReportTimeTests(unittest.TestCase):
    def setUp(self):
        self.start = dt.date(2026, 12, 14)
        self.buckets = [
            dict(day="2026-12-15", hour=10, kind="app", id="browser", name="Browser",
                 system=False, foreground=60, background=120),
            dict(day="2026-12-15", hour=10, kind="site", id="example.com", name="example.com",
                 system=False, foreground=30, background=80),
        ]
        self.state = dict(systemOverrides={}, hideSystem=True, modes={})

    def test_weekly_totals_do_not_add_sites(self):
        for mode, total, site in (("foreground", 60, 30), ("background", 120, 80), ("both", 180, 110)):
            report = weekly.aggregate(self.buckets, self.start, time_mode=mode)
            self.assertEqual(report["total"], total)
            self.assertEqual(report["sites"][0][1], site)

    def test_rankings_use_selected_time(self):
        for mode, total in (("foreground", 60), ("background", 120), ("both", 180)):
            rows = aggregate_rows(self.buckets, "app", self.state, False, True, mode)
            self.assertEqual(rows[0]["total"], total)


if __name__ == "__main__":
    unittest.main()
