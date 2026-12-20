import base64
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
UBUNTU = ROOT / "apps/ubuntu"
sys.path.insert(0, str(UBUNTU))
from grouping import aggregate_rows, mode_breakdown


class Reports(unittest.TestCase):
    def test_mixed_device_modes(self):
        state = dict(systemOverrides={}, hideSystem=False, modes={"app:mac": "Both"})
        rows = [dict(kind="app", id=key, name="Example", system=False, foreground=1,
                     background=0, _device=key) for key in ("mac", "local", "mac")]
        row, = aggregate_rows(rows, "app", state, True, False)
        self.assertEqual(row["mode"], "Mixed")
        self.assertEqual(mode_breakdown(row, {"mac": dict(name="Laptop", platform="Mac")}),
                         "This Ubuntu PC — Foreground only\nLaptop · Mac — Both")
        state["modes"]["app:mac"] = "Foreground only"
        self.assertEqual(aggregate_rows(rows, "app", state, True, False)[0]["mode"], "Foreground only")

    def test_merge_preserves_seconds(self):
        for kind, names in [('app', ['Brave Web Browser', 'Brave Browser']),
                            ('site', ['www.Example.com', 'example.com'])]:
            rows = [dict(kind=kind, id=n, name=n, system=False, foreground=10,
                         background=4, _device=str(i)) for i, n in enumerate(names)]
            for mode, total in [('Foreground only', 20), ('Background only', 8),
                                ('Both', 28), ('Excluded', 0)]:
                state = dict(modes={kind+':'+n: mode for n in names},
                             systemOverrides={}, hideSystem=False)
                for merge in (True, False):
                    result = aggregate_rows(rows, kind, state, merge, True)
                    self.assertEqual(sum(r['total'] for r in result), total)
                    self.assertEqual(len(result), 0 if not total else 1 if merge else 2)

    def test_distinct_subdomains(self):
        rows = [dict(kind='site', id=n, name=n, system=False, foreground=1,
                     background=0, _device=str(i)) for i, n in enumerate(['mail.test', 'docs.test'])]
        state = dict(modes={}, systemOverrides={}, hideSystem=False)
        self.assertEqual(len(aggregate_rows(rows, 'site', state, True, True)), 2)


class Browser(unittest.TestCase):
    def test_extension_id(self):
        manifest = json.loads((ROOT/'shared/browser-extension/manifest.json').read_text())
        digest = hashlib.sha256(base64.b64decode(manifest['key'])).hexdigest()[:32]
        ident = ''.join(chr(97+int(c, 16)) for c in digest)
        from extension_ids import allowed_origins
        config = ROOT / 'shared/store-extension-id.txt'
        origins = allowed_origins(config)
        self.assertIn(f'chrome-extension://{ident}/', origins)
        store_id = config.read_text().strip() if config.exists() else ''
        if store_id:
            self.assertIn(f'chrome-extension://{store_id}/', origins)
        self.assertIn(ident, (ROOT/'apps/macos/Sources/Tracker.swift').read_text())

    def test_native_host(self):
        for snap in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)/'tempolens'
                root.mkdir()
                host = root/'native-host.py'
                host.write_bytes((UBUNTU/'native-host.py').read_bytes())
                env = dict(os.environ, XDG_DATA_HOME=tmp if not snap else tmp+'/other',
                           SNAP_USER_COMMON=tmp if snap else '')
                msg = json.dumps(dict(type='snapshot', browser='Brave', tabs=[])).encode()
                for ready in (False, True):
                    if ready:
                        (root/'heartbeat').touch()
                    out = subprocess.check_output([sys.executable, str(host)], env=env,
                                                  input=struct.pack('<I',len(msg))+msg)
                    self.assertEqual(len(out)-4, struct.unpack('<I', out[:4])[0])
                    self.assertEqual(json.loads(out[4:])['ok'], ready)
                self.assertEqual(len(list((root/'Inbox').glob('*.json'))), 1)
