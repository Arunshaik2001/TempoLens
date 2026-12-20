"""Native messaging origins for the development and optional store extension."""
from pathlib import Path
import re

DEVELOPMENT_ID = "ilmlaehcdoebbjnoebdehhcbfckbhjpb"

def store_id_from_file(config_file):
    path = Path(config_file)
    store_id = path.read_text().strip() if path.exists() else ""
    if store_id and not re.fullmatch(r"[a-p]{32}", store_id):
        raise ValueError("Store extension ID must contain 32 lowercase letters a through p")
    return store_id

def store_url(config_file):
    store_id = store_id_from_file(config_file)
    if not store_id:
        raise ValueError("Missing Chrome Web Store ID")
    return "https://chromewebstore.google.com/detail/tempolens/" + store_id

def allowed_origins(config_file):
    store_id = store_id_from_file(config_file)
    ids = list(dict.fromkeys([DEVELOPMENT_ID] + ([store_id] if store_id else [])))
    return ["chrome-extension://" + extension_id + "/" for extension_id in ids]

def register_firefox(home, host):
    """Firefox uses an add-on ID, not Chromium origin URLs."""
    import json
    folder = Path(home) / ".mozilla/native-messaging-hosts"
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"name": "com.tempolens.host", "description": "TempoLens local activity bridge",
                "path": str(host), "type": "stdio",
                "allowed_extensions": ["tempolens@tempolens.local"]}
    (folder / "com.tempolens.host.json").write_text(json.dumps(manifest, indent=2) + "\n")
