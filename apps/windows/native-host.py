import json
import os
from pathlib import Path
import re
import struct
import sys
import time
import uuid


def accept(obj, root):
    if obj["type"] != "snapshot" or obj["browser"] not in ("Chrome", "Brave", "Firefox"):
        raise ValueError
    profile = obj.get("profile") or "legacy"
    if not re.fullmatch(r"[\w-]{1,96}", profile):
        raise ValueError
    tabs = []
    for tab in obj["tabs"]:
        domain = tab["domain"].lower()
        if re.fullmatch(r"[a-z0-9_.-]{1,253}|\[[a-f0-9:]+\]", domain):
            tabs.append(dict(domain=domain, selected=bool(tab.get("selected")), icon=tab.get("icon")))
    if time.time() - (root / "heartbeat").stat().st_mtime > 90:
        raise ValueError
    path = root / "Inbox" / (uuid.uuid4().hex + ".json")
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(dict(type="snapshot", browser=obj["browser"], profile=profile,
                                    paused=bool(obj.get("paused")), tabs=tabs)), encoding="ascii")
    temp.replace(path)


if __name__ == "__main__":
    try:
        size, = struct.unpack("<I", sys.stdin.buffer.read(4))
        if size > 1048576:
            raise ValueError
        accept(json.loads(sys.stdin.buffer.read(size)), Path(os.environ["LOCALAPPDATA"]) / "TempoLens")
        result = dict(ok=True, platform="Windows")
    except (OSError, ValueError, KeyError, AttributeError, TypeError, struct.error):
        result = dict(ok=False, error="Check the message and open TempoLens on Windows")
    data = json.dumps(result).encode()
    sys.stdout.buffer.write(struct.pack("<I", len(data)) + data)
