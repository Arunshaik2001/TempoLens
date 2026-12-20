import datetime as dt
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/ubuntu"))
import weekly


class CumulativeTests(unittest.TestCase):
    def test_simultaneous_apps_count_separately_with_or_without_spans(self):
        start = dt.date(2026, 12, 14)
        app = dict(day=start.isoformat(), hour=10, kind="app", system=False,
                   foreground=0, background=3600,
                   spans=[dict(start=0, end=3600, foreground=False)])
        rows = [dict(app, id=str(i), name=str(i)) for i in range(26)]
        rows[0].pop("spans")
        rows.append(dict(app, id="browser", name="Browser", foreground=3600,
                         background=0, spans=[dict(start=0, end=3600, foreground=True)]))
        rows.append(dict(app, kind="site", id="example.com", name="Example"))
        for mode, hours in (("foreground", 1), ("background", 26), ("both", 27)):
            report = weekly.aggregate(rows, start, time_mode=mode)
            self.assertEqual(report["total"], hours * 3600)
