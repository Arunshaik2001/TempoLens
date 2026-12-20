"""Build Firefox and Safari resources from the same worker and popup."""
import json
from pathlib import Path
import sys
import zipfile

SOURCE = Path(__file__).resolve().parent / "browser-extension"

def build(browser, destination):
    if browser not in ("firefox", "safari"):
        raise ValueError("Expected firefox or safari")
    manifest = json.loads((SOURCE / "manifest.json").read_text())
    manifest.pop("key", None)
    manifest["permissions"].remove("favicon")
    manifest["background"] = {"scripts": ["worker.js"]}
    if browser == "firefox":
        manifest["browser_specific_settings"] = {"gecko": {
            "id": "tempolens@tempolens.local", "strict_min_version": "140.0",
            "data_collection_permissions": {"required": ["none"]}}}
    else:
        manifest["background"]["persistent"] = False
    files = {name: (SOURCE / name).read_bytes() for name in
             ("icon.png", "popup.html", "popup.css", "popup.js", "worker.js")}
    files["manifest.json"] = json.dumps(manifest, indent=2).encode()
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if browser == "firefox":
        with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in files.items():
                archive.writestr(name, data)
    else:
        destination.mkdir(exist_ok=True)
        for name, data in files.items():
            (destination / name).write_bytes(data)

if __name__ == "__main__":
    build(*sys.argv[1:])
