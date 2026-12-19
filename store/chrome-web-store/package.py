#!/usr/bin/env python3
"""Build the Chrome Web Store ZIP without changing the development extension."""
import json
from pathlib import Path
import sys
import zipfile

root = Path(__file__).resolve().parents[2]
source = root / "shared/browser-extension"
manifest = json.loads((source / "manifest.json").read_text())
assert manifest["manifest_version"] == 3
# The store assigns the published ID. The unpacked development key stays local.
manifest.pop("key", None)
output = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name(
    "TempoLens-" + manifest["version"] + ".zip")
output.parent.mkdir(parents=True, exist_ok=True)
files = ("icon.png", "manifest.json", "popup.css", "popup.html", "popup.js", "worker.js")
with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
    for name in files:
        data = (json.dumps(manifest, indent=2) + "\n").encode() if name == "manifest.json" else (source / name).read_bytes()
        info = zipfile.ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o100644 << 16
        archive.writestr(info, data)
print(output)
