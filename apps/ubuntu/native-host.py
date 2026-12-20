#!/usr/bin/python3
import json
import os
from pathlib import Path
import struct
import sys
import time
import uuid

root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "tempolens" / "Inbox"
if Path(__file__).parent == Path(os.environ.get("SNAP_USER_COMMON", "/nonexistent")) / "tempolens":
    root = Path(__file__).parent / "Inbox"

def reply(ok, error=None):
    data = json.dumps({"ok": ok, "platform": "Ubuntu", "error": error}).encode()
    sys.stdout.buffer.write(struct.pack("<I", len(data)) + data)
    sys.stdout.buffer.flush()
try:
    header = sys.stdin.buffer.read(4)
    size = struct.unpack("<I", header)[0]
    if size > 1048576: raise ValueError("Too large")
    data = sys.stdin.buffer.read(size)
    obj = json.loads(data)
    if obj.get("type") != "snapshot" or obj.get("browser") not in ("Brave", "Chrome", "Firefox") or not isinstance(obj.get("tabs"), list):
        raise ValueError("Invalid message")
    heartbeat = root.parent / "heartbeat"
    if not heartbeat.exists() or time.time() - heartbeat.stat().st_mtime > 90:
        reply(False, "Open TempoLens on Ubuntu")
        sys.exit(0)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = root / (str(uuid.uuid4()) + ".json")
    temp = path.with_suffix(".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f: f.write(data)
    os.replace(temp, path)
    reply(True)
except (ValueError, OSError, struct.error, TypeError):
    reply(False)
