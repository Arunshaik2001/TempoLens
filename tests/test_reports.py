import datetime
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'apps/ubuntu'))
try:
    from app import Gtk, TempoApp, box
except (ImportError, ValueError):
    Gtk = None


@unittest.skipUnless(Gtk and (os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY')), 'GTK desktop required')
class DeviceReports(unittest.TestCase):
    def test_device_sections(self):
        Gtk.init()
        app = TempoApp()
        today = datetime.date.today()
        app.report_date = today - datetime.timedelta(days=1)

        def device(platform):
            return dict(name='Laptop', platform=platform, buckets={
                (day, kind): dict(kind=kind, id=platform+kind, name=platform+kind,
                                  foreground=10, background=2, system=False,
                                  day=day.isoformat(), hour=1)
                for day in [today, app.report_date] for kind in ['app', 'site']})

        app.tracker = SimpleNamespace(snapshot=lambda: device('Ubuntu'),
                                      state=dict(systemOverrides={}, modes={}, hideSystem=False))
        app.server = SimpleNamespace(peers={'remote': device('Mac')})

        def sections():
            body = box()
            app.report(body)
            return [w for w in body if isinstance(w, Gtk.Expander)]

        for app.page in ('Today', 'History'):
            app.settings['mergeDevices'] = False
            app.scope = 'all'
            local, remote = sections()
            self.assertEqual(local.get_label_widget().get_text(), 'This Ubuntu PC')
            self.assertEqual(remote.get_label_widget().get_text(), 'Laptop · Mac')
            for section, platform in [(local, 'Ubuntu'), (remote, 'Mac')]:
                for panel, kind in zip(section.get_child(), ['app','site'], strict=True):
                    row = list(panel)[1].get_first_child()
                    self.assertEqual(list(row)[1].get_first_child().get_text(), platform+kind)
            local.set_expanded(False)
            remote.set_expanded(True)
            self.assertEqual([s.get_expanded() for s in sections()], [False, True])
            app.scope = 'remote'
            self.assertFalse(sections())
            app.scope = 'all'
            app.settings['mergeDevices'] = True
            self.assertFalse(sections())

    def test_hour_hit_testing_and_durations(self):
        from app import hour_at, exact_time
        for width in (220, 557, 1024):
            self.assertEqual(hour_at(0, width), 0)
            self.assertEqual(hour_at(width, width), 23)
            for hour in range(24):
                x = (hour + 0.5) * (width + 3) / 24 - 1.5
                self.assertEqual(hour_at(x, width), hour)
        self.assertEqual(exact_time(0), '0s')
        self.assertEqual(exact_time(75.8), '1m 15s')
        self.assertEqual(exact_time(3661), '1h 1m 1s')
