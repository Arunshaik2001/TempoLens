#!/usr/bin/python3
"""Repair user-level Brave and Chrome native messaging registrations."""
import json
import os
from pathlib import Path
import shutil
import time
from extension_ids import allowed_origins, register_firefox

data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
root = data / "tempolens"
host = root / "app/native-host.py"
if not host.is_file():
    raise SystemExit("TempoLens is missing. Extract the latest archive and run ./install.sh first.")
host.chmod(0o755)
register_firefox(Path.home(), host)
manifest = {"name": "com.tempolens.host", "description": "TempoLens local activity bridge",
            "path": str(host), "type": "stdio",
            "allowed_origins": allowed_origins(root / "app/store-extension-id.txt")}
for browser in ("BraveSoftware/Brave-Browser", "google-chrome"):
    folder = config / browser / "NativeMessagingHosts"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "com.tempolens.host.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("Registered:", folder)
snap = Path.home() / "snap/brave"
if (snap / "current").is_dir():
    bridge = snap / "common/tempolens"
    bridge.mkdir(mode=0o700, parents=True, exist_ok=True)
    (bridge / "Inbox").mkdir(mode=0o700, exist_ok=True)
    snap_host = bridge / "native-host.py"
    shutil.copy2(host, snap_host)
    snap_host.chmod(0o700)
    folder = snap / "current/.config/BraveSoftware/Brave-Browser/NativeMessagingHosts"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    (folder / "com.tempolens.host.json").write_text(json.dumps(dict(manifest, path=str(snap_host)), indent=2) + "\n")
    print("Registered Snap Brave:", folder)
heartbeat = root / "heartbeat"
print("Tracker heartbeat:", "recent" if heartbeat.exists() and time.time() - heartbeat.stat().st_mtime < 20 else "not recent")
print("Install TempoLens from the Chrome Web Store via Browsers in TempoLens.")
print("Brave on Snap:", bool(shutil.which("snap") and Path("/snap/brave").exists()))
print("Open TempoLens, then reload its extension in the browser.")
