import datetime as dt
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/ubuntu"))
import weekly

def app(ident, fg, bg, spans=None, **extra):
    return dict(day="2026-12-14", hour=0, kind="app", id=ident, name=ident,
                system=False, foreground=fg, background=bg, spans=spans, **extra)

def span(start, end, fg):
    return dict(start=start, end=end, foreground=fg)

class CoverageTests(unittest.TestCase):
    def test_union_and_modes(self):
        rows = [app("a", 60, 40, [span(0, 60, True), span(60, 100, False)]),
                app("b", 0, 90, [span(10, 100, False)])]
        for mode, seconds in (("foreground", 60), ("background", 90), ("both", 100)):
            self.assertEqual(weekly.coverage(rows, mode), (seconds, False))
        self.assertEqual(weekly.coverage(rows, "background", {"b": True}), (40, False))
        rows.append(dict(rows[0], kind="site"))
        self.assertEqual(weekly.aggregate(rows, dt.date(2026, 12, 14), time_mode="both")["total"], 100)

    def test_legacy_is_bounded_and_disclosed(self):
        rows = [app(str(i), 0, 5000) for i in range(10)]
        self.assertEqual(weekly.coverage(rows, "background"), (3600, True))
        mixed = [app("a", 0, 100, [span(0, 100, False)]), app("b", 0, 90)]
        self.assertEqual(weekly.coverage(mixed, "background"), (100, True))

    def test_devices_share_absolute_intervals(self):
        a = app("a", 100, 0, [span(100, 200, True)])
        b = dict(app("b", 100, 0, [span(150, 250, True)]), hour=1)
        self.assertEqual(weekly.coverage([a, b]), (150, False))

if __name__ == "__main__": unittest.main()
