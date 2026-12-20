import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("extension_ids", ROOT / "apps/ubuntu/extension_ids.py")
ids = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ids)

class StoreReleaseTests(unittest.TestCase):
    def test_origins(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "id.txt"
            self.assertEqual(len(ids.allowed_origins(config)), 1)
            config.write_text("a" * 32 + "\n")
            self.assertEqual(ids.allowed_origins(config)[1], "chrome-extension://" + "a" * 32 + "/")
            config.write_text(ids.DEVELOPMENT_ID)
            self.assertEqual(len(ids.allowed_origins(config)), 1)
            config.write_text("invalid")
            with self.assertRaises(ValueError):
                ids.allowed_origins(config)

    def test_store_link(self):
        config = ROOT / "shared/store-extension-id.txt"
        self.assertEqual(ids.store_url(config), "https://chromewebstore.google.com/detail/tempolens/jfpmaagjbeimnjdjijlpecpebfbfonnj")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "id.txt"
            for invalid in ("", "invalid/path"):
                path.write_text(invalid)
                with self.assertRaises(ValueError):
                    ids.store_url(path)

    def test_zip(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "extension.zip"
            subprocess.run([sys.executable, str(ROOT / "store/chrome-web-store/package.py"), str(output)], check=True)
            with zipfile.ZipFile(output) as archive:
                self.assertEqual(set(archive.namelist()), {"manifest.json", "icon.png", "popup.html", "popup.css", "popup.js", "worker.js"})
                manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(manifest["manifest_version"], 3)
                self.assertNotIn("key", manifest)
                self.assertIn(manifest["background"]["service_worker"], archive.namelist())
                self.assertIn(manifest["action"]["default_popup"], archive.namelist())

if __name__ == "__main__":
    unittest.main()
