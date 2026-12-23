"""Per-user Windows installer. Build using package.ps1."""
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import winreg
import zipfile

import psutil
from extension_ids import allowed_origins


def install():
    bundle = Path(__file__).resolve().parent
    dest = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "TempoLens"
    exe = dest / "TempoLens.exe"
    for process in psutil.process_iter(["exe"]):
        if process.info["exe"] and Path(process.info["exe"]) == exe:
            raise RuntimeError("Choose Stop Tracker in the TempoLens tray menu, then retry.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        with zipfile.ZipFile(bundle / "payload.zip") as archive:
            archive.extractall(work)
        source = Path(work)
        origins = allowed_origins(source / "_internal" / "store-extension-id.txt")
        for name in ("TempoLens.exe", "Bridge.exe", "TempoLens.ico"):
            if not (source / name).is_file():
                raise RuntimeError("Incomplete installer")
        shutil.copytree(source, dest, dirs_exist_ok=True)
    for vendor in (r"Google\Chrome", r"BraveSoftware\Brave-Browser", "Mozilla"):
        manifest = dict(name="com.tempolens.host", description="TempoLens",
                        path=str(dest / "Bridge.exe"), type="stdio")
        if vendor == "Mozilla":
            manifest["allowed_extensions"] = ["tempolens@tempolens.local"]
            path = dest / "firefox.json"
        else:
            manifest["allowed_origins"] = origins
            path = dest / "chromium.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        key = rf"Software\{vendor}\NativeMessagingHosts\com.tempolens.host"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as reg:
            winreg.SetValueEx(reg, "", 0, winreg.REG_SZ, str(path))
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-Command",
                    """$ErrorActionPreference='Stop'
                    $link=(New-Object -ComObject WScript.Shell).CreateShortcut(
                        [IO.Path]::Combine([Environment]::GetFolderPath('Programs'),'TempoLens.lnk'))
                    $link.TargetPath=$env:TEMPOLENS_TARGET
                    $link.IconLocation=$env:TEMPOLENS_TARGET+',0'
                    $link.Save()"""], env=dict(os.environ, TEMPOLENS_TARGET=str(exe)),
                   creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    return exe


if __name__ == "__main__":
    prompt = ctypes.windll.user32.MessageBoxW
    if prompt(None, "Install TempoLens for your Windows account and register its browser bridge?",
              "TempoLens Setup", 0x24) == 6:
        try:
            target = install()
            if prompt(None, "Installation complete. Open TempoLens now?", "TempoLens Setup", 0x24) == 6:
                subprocess.Popen([str(target)], cwd=target.parent,
                                 env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"))
        except Exception as error:
            prompt(None, str(error), "TempoLens installation failed", 0x10)
            sys.exit(1)
