"""Build Firefox resources from the same worker and popup."""
import json
from pathlib import Path
import sys
import zipfile

SOURCE = Path(__file__).resolve().parent / "browser-extension"

def build(browser, destination):
    if browser != "firefox":
        raise ValueError("Expected firefox")
    manifest = json.loads((SOURCE / "manifest.json").read_text())
    manifest.pop("key", None)
    manifest["permissions"].remove("favicon")
    manifest["background"] = {"scripts": ["worker.js"]}
    manifest["browser_specific_settings"] = {"gecko": {
        "id": "tempolens@tempolens.local", "strict_min_version": "140.0",
        "data_collection_permissions": {"required": ["none"]}}}
    files = {name: (SOURCE / name).read_bytes() for name in
             ("icon.png", "popup.html", "popup.css", "popup.js", "worker.js")}
    files["manifest.json"] = json.dumps(manifest, indent=2).encode()
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)

if __name__ == "__main__":
    build(*sys.argv[1:])
