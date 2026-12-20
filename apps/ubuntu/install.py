#!/usr/bin/python3
"""Install the per-user TempoLens files. Existing activity data is preserved."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from extension_ids import allowed_origins, register_firefox

source = Path(__file__).resolve().parent
data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
target = data / "tempolens" / "app"
extension_source = source.parents[1] / "shared/browser-extension"
if not (extension_source / "manifest.json").is_file():
    raise SystemExit("Missing browser-extension folder. Extract the complete package first.")
store_id_file = source.parents[1] / "shared/store-extension-id.txt"
origins = allowed_origins(store_id_file)
try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Gtk, Adw
    import cairo
except (ImportError, ValueError):
    raise SystemExit("Install dependencies first:\nsudo apt install python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-4.0 gir1.2-adw-1 openssl")

target.mkdir(parents=True, exist_ok=True)
if store_id_file.exists():
    shutil.copy2(store_id_file, target / "store-extension-id.txt")
else:
    (target / "store-extension-id.txt").write_text("")
shutil.copytree(extension_source, target / "browser-extension", dirs_exist_ok=True)
for item in source.iterdir():
    if item.name in ("install.py", "__pycache__"): continue
    dest = target / item.name
    if item.is_dir(): shutil.copytree(item, dest, dirs_exist_ok=True)
    else: shutil.copy2(item, dest)
subprocess.run(["/usr/bin/python3", str(source.parents[1] / "shared/package_browser.py"),
                "firefox", str(target / "TempoLens-firefox.zip")], check=True)
host = target / "native-host.py"
host.chmod(0o755)
register_firefox(Path.home(), host)
manifest = {"name": "com.tempolens.host", "description": "TempoLens local activity bridge",
            "path": str(host), "type": "stdio",
            "allowed_origins": origins}
for browser in ("BraveSoftware/Brave-Browser", "google-chrome"):
    folder = config / browser / "NativeMessagingHosts"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "com.tempolens.host.json").write_text(json.dumps(manifest, indent=2) + "\n")

extension = target / "gnome-extension"
metadata = json.loads((extension / "metadata.json").read_text())
uuid = metadata["uuid"]
shell_target = data / "gnome-shell/extensions" / uuid
shutil.copytree(extension, shell_target, dirs_exist_ok=True)

def quote(value):
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"').replace(chr(96), "\\" + chr(96)).replace("$", "\\$") + '"'
desktop = data / "applications/tempolens.desktop"
desktop.parent.mkdir(parents=True, exist_ok=True)
desktop.write_text("[Desktop Entry]\nType=Application\nName=TempoLens\n"
    "Comment=Activity monitor\nExec=/usr/bin/python3 " + quote(target / "app.py") +
    "\nIcon=" + str(target / "browser-extension/icon.png") + "\nTerminal=false\nCategories=Utility;Monitor;\n")
# GApplication notification actions can reactivate TempoLens through D-Bus.
activation = data / "applications/local.tempolens.Desktop.desktop"
activation.write_text("[Desktop Entry]\nType=Application\nName=TempoLens\nNoDisplay=true\n"
    "DBusActivatable=true\nExec=/usr/bin/python3 " + quote(target / "app.py") + "\n")
service = data / "dbus-1/services/local.tempolens.Desktop.service"
service.parent.mkdir(parents=True, exist_ok=True)
service.write_text("[D-BUS Service]\nName=local.tempolens.Desktop\nExec=/usr/bin/python3 " +
                   quote(target / "app.py") + " --gapplication-service\n")
try:
    result = subprocess.run(["gnome-extensions", "enable", uuid], capture_output=True, text=True, timeout=10)
    enabled = result.returncode == 0
except (OSError, subprocess.TimeoutExpired):
    enabled = False
print("Installed TempoLens:", target)
print("GNOME bridge:", "enabled" if enabled else "log out and back in, then run: gnome-extensions enable " + uuid)
print("Launch TempoLens from the application menu or run:")
print("/usr/bin/python3", quote(target / "app.py"))
