"""Version 2 sync. Cursors are scoped to one server lifetime; uploads are idempotent."""
import base64
import hashlib
import json
import os
import sqlite3
from pathlib import Path
import uuid


class ResetUpload(Exception):
    """The sender's acknowledged baseline is no longer available."""


def public_device(device):
    return {key: value for key, value in device.items() if not key.startswith("_")}


class Publisher:
    """Persistent change index. Cursors survive server restarts."""
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        os.chmod(path, 0o600)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, metadata TEXT, born INTEGER, revision INTEGER);
            CREATE TABLE IF NOT EXISTS entries (device TEXT, field TEXT, key TEXT, value TEXT, revision INTEGER,
                PRIMARY KEY(device,field,key));
            CREATE TABLE IF NOT EXISTS removed (id TEXT PRIMARY KEY, revision INTEGER);
            CREATE INDEX IF NOT EXISTS entry_revisions ON entries(device,field,revision);
        """)
        meta = dict(self.db.execute("SELECT key,value FROM meta"))
        self.epoch = meta.get("epoch", str(uuid.uuid4()))
        self.revision = int(meta.get("revision", 0))
        self.devices = {}
        self.removed = dict(self.db.execute("SELECT id,revision FROM removed"))
        for ident, metadata, born, rev in self.db.execute("SELECT id,metadata,born,revision FROM devices"):
            data = json.loads(metadata)
            data.update({"id": ident, "buckets": {}, "icons": {}})
            self.devices[ident] = {"data": data, "born": born, "meta": rev, "latest": max(born, rev),
                                   "versions": {"buckets": {}, "icons": {}}}
        for ident, field, key, value, rev in self.db.execute(
                "SELECT device,field,key,value,revision FROM entries"):
            entry = self.devices.get(ident)
            if not entry: continue
            entry["versions"][field][key] = rev
            entry["latest"] = max(entry["latest"], rev)
            if value is not None: entry["data"][field][key] = json.loads(value)
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES ('epoch',?)", (self.epoch,))

    def refresh(self, devices):
        current = {d["id"].lower(): {
            "id": d["id"].lower(), "name": d["name"], "platform": d.get("platform", ""),
            "buckets": d.get("buckets") or {}, "icons": d.get("icons") or {},
            **({"inventory": d["inventory"]} if d.get("inventory") is not None else {})
        } for d in devices}
        previous_revision = self.revision
        with self.db:
            for ident in set(self.devices) - set(current):
                self.revision += 1
                self.removed[ident] = self.revision
                del self.devices[ident]
                self.db.execute("DELETE FROM devices WHERE id=?", (ident,))
                self.db.execute("DELETE FROM entries WHERE device=?", (ident,))
                self.db.execute("INSERT OR REPLACE INTO removed VALUES (?,?)", (ident, self.revision))
            for ident, device in current.items():
                old = self.devices.get(ident)
                if old and old["data"] == device: continue
                self.revision += 1
                rev = self.revision
                self.removed.pop(ident, None)
                self.db.execute("DELETE FROM removed WHERE id=?", (ident,))
                previous = old["data"] if old else {}
                versions = old["versions"] if old else {"buckets": {}, "icons": {}}
                for field in ("buckets", "icons"):
                    before, after = previous.get(field) or {}, device.get(field) or {}
                    for key in set(before) | set(after):
                        if before.get(key) == after.get(key): continue
                        versions[field][key] = rev
                        value = json.dumps(after[key], separators=(",", ":")) if key in after else None
                        self.db.execute("INSERT OR REPLACE INTO entries VALUES (?,?,?,?,?)",
                                        (ident, field, key, value, rev))
                metadata = {k: v for k, v in device.items() if k not in ("id", "buckets", "icons")}
                old_metadata = {k: v for k, v in previous.items() if k not in ("id", "buckets", "icons")}
                meta_rev = rev if not old or metadata != old_metadata else old["meta"]
                born = old["born"] if old else rev
                self.devices[ident] = {"data": device, "versions": versions, "meta": meta_rev, "born": born, "latest": rev}
                self.db.execute("INSERT OR REPLACE INTO devices VALUES (?,?,?,?)",
                                (ident, json.dumps(metadata, separators=(",", ":")), born, meta_rev))
            if self.revision != previous_revision:
                self.db.execute("INSERT OR REPLACE INTO meta VALUES ('revision',?)", (str(self.revision),))

    def changes(self, cursor, exclude):
        valid = (isinstance(cursor, dict) and cursor.get("epoch") == self.epoch
                 and isinstance(cursor.get("revision"), int)
                 and 0 <= cursor["revision"] <= self.revision)
        since = cursor["revision"] if valid else -1
        patches = []
        for ident, entry in self.devices.items():
            if ident == exclude: continue
            reset = not valid or entry["born"] > since
            if not reset and entry["latest"] <= since: continue
            data = entry["data"]
            patch = {"id": ident, "name": data["name"], "platform": data["platform"], "reset": reset}
            for field, deleted in (("buckets", "deleted"), ("icons", "removedIcons")):
                values = data[field]
                keys = set(values) if reset else {row[0] for row in self.db.execute(
                    "SELECT key FROM entries WHERE device=? AND field=? AND revision>?", (ident, field, since))}
                patch[field] = {k: values[k] for k in keys if k in values}
                patch[deleted] = [k for k in keys if k not in values]
            if (reset or entry["meta"] > since) and data.get("inventory") is not None:
                patch["inventory"] = data["inventory"]
            if reset or patch["buckets"] or patch["deleted"] or patch["icons"] or patch["removedIcons"] or entry["meta"] > since:
                patches.append(patch)
        removed = [ident for ident, rev in self.removed.items() if rev > since and ident != exclude] if valid else []
        return {"version": 2, "cursor": {"epoch": self.epoch, "revision": self.revision},
                "reset": not valid, "devices": patches, "removedDevices": removed}


def apply_upload(parent, upload):
    ident = str(uuid.UUID(upload["id"]))
    old = parent.peers.get(ident, {})
    token, base, reset = upload["next"], upload.get("base"), upload.get("reset") is True
    if not isinstance(token, str) or len(token) > 100 or not token:
        raise ValueError("Invalid sync token")
    if old.get("_uploadToken") == token:
        return ident  # An acknowledgement was lost.
    if not reset and (not old.get("_uploadToken") or old["_uploadToken"] != base):
        raise ResetUpload()
    buckets = {} if reset else dict(old.get("buckets", {}))
    icons = set() if reset else set(old.get("_iconKeys", []))
    incoming = upload.get("buckets", {})
    if not isinstance(incoming, dict) or not isinstance(upload.get("deleted", []), list):
        raise ValueError("Invalid bucket changes")
    for key in upload.get("deleted", []): buckets.pop(key, None)
    buckets.update(incoming)
    for key in upload.get("removedIcons", []): icons.discard(key)
    icon_dir = getattr(parent, "icon_dir", parent.root / "Icons")
    icon_dir.mkdir(exist_ok=True, mode=0o700)
    for key, encoded in upload.get("icons", {}).items():
        if not isinstance(key, str) or len(key) > 253 or not isinstance(encoded, str) or len(encoded) > 22000:
            raise ValueError("Invalid icon")
        image = base64.b64decode(encoded, validate=True)
        if not image.startswith(bytes.fromhex("89504e470d0a1a0a")) or len(image) > 16384:
            raise ValueError("Invalid icon")
        target = icon_dir / (hashlib.sha256(key.lower().encode()).hexdigest() + ".png")
        if not target.exists() or target.read_bytes() != image:
            temp = target.with_suffix("." + uuid.uuid4().hex + ".tmp")
            temp.write_bytes(image)
            temp.replace(target)
        icons.add(key)
    device = {"id": ident, "name": str(upload["name"])[:100], "platform": str(upload["platform"])[:30],
              "buckets": buckets, "_uploadToken": token, "_iconKeys": sorted(icons)}
    inventory = upload.get("inventory", None if reset else old.get("inventory"))
    if inventory is not None: device["inventory"] = inventory
    if device != old:
        parent.peer_store.save(device, reset=reset, buckets=incoming, deleted=upload.get("deleted", []))
        parent.peers[ident] = device
    return ident


def published_peers(parent, exclude):
    for ident, peer in parent.peers.items():
        if ident == exclude: continue
        device = public_device(peer)
        icons = {}
        for key in peer.get("_iconKeys", []):
            path = parent.root / "Icons" / (hashlib.sha256(key.lower().encode()).hexdigest() + ".png")
            if path.is_file() and path.stat().st_size <= 16384:
                icons[key] = base64.b64encode(path.read_bytes()).decode()
        if icons: device["icons"] = icons
        yield device


class PeerStore:
    """Persist received changes without rewriting every peer's history."""
    def __init__(self, path, legacy):
        self.db = sqlite3.connect(path, check_same_thread=False)
        os.chmod(path, 0o600)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS sync_times (peer TEXT PRIMARY KEY, completed REAL);
            CREATE TABLE IF NOT EXISTS peers (id TEXT PRIMARY KEY, metadata TEXT);
            CREATE TABLE IF NOT EXISTS buckets (peer TEXT, key TEXT, value TEXT, PRIMARY KEY(peer,key));
        """)
        if not self.db.execute("SELECT 1 FROM meta WHERE key='initialized'").fetchone():
            for peer in legacy.values(): self.save(peer, reset=True, buckets=peer.get("buckets", {}), deleted=[])
            with self.db: self.db.execute("INSERT INTO meta VALUES ('initialized','1')")

    def load(self):
        peers = {}
        for ident, metadata in self.db.execute("SELECT id,metadata FROM peers"):
            peers[ident] = dict(json.loads(metadata), buckets={})
        for ident, key, value in self.db.execute("SELECT peer,key,value FROM buckets"):
            if ident in peers: peers[ident]["buckets"][key] = json.loads(value)
        return peers

    def save(self, peer, reset, buckets, deleted):
        ident = peer["id"]
        metadata = {k: v for k, v in peer.items() if k != "buckets"}
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO peers VALUES (?,?)",
                            (ident, json.dumps(metadata, separators=(",", ":"))))
            if reset: self.db.execute("DELETE FROM buckets WHERE peer=?", (ident,))
            self.db.executemany("DELETE FROM buckets WHERE peer=? AND key=?", ((ident, k) for k in deleted))
            self.db.executemany("INSERT OR REPLACE INTO buckets VALUES (?,?,?)",
                ((ident, key, json.dumps(value, separators=(",", ":"))) for key, value in buckets.items()))

    def sync_times(self):
        return dict(self.db.execute("SELECT peer, completed FROM sync_times"))

    def record_sync(self, ident, completed):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO sync_times VALUES (?, ?)", (ident, completed))

    def forget(self, ident):
        with self.db:
            self.db.execute("DELETE FROM sync_times WHERE peer=?", (ident,))
            self.db.execute("DELETE FROM peers WHERE id=?", (ident,))
            self.db.execute("DELETE FROM buckets WHERE peer=?", (ident,))


# Role handoff. Only matching content identifiers cross the wire for cached
# entries. Include device, field and key so matches can't move between records.
def content_index(device):
    def normalize(value):
        # Swift Codable may write a whole-valued Double without a decimal point.
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, dict):
            return {k: normalize(v) for k, v in value.items()}
        if isinstance(value, list):
            return [normalize(v) for v in value]
        return value

    index = {}
    def add(field, key, value):
        record = [device["id"].lower(), field, key, normalize(value)]
        data = json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)
        index[hashlib.sha256(data.encode()).hexdigest()] = (field, key)
    for field in ("buckets", "icons"):
        for key, value in (device.get(field) or {}).items():
            add(field, key, value)
    if device.get("inventory") is not None:
        add("inventory", None, device["inventory"])
    return index


def cached_device(root, device):
    """Load only icons belonging to this device's application/site inventory."""
    device = dict(device)
    names = {"app:" + item["id"] for item in device.get("inventory") or []}
    for bucket in device["buckets"].values():
        if "id" in bucket:
            names.add(("app:" if bucket.get("kind") == "app" else "") + bucket["id"])
    names.update(device.get("_iconKeys", []))
    icons = {}
    for key in names:
        file = root / "Icons" / (hashlib.sha256(key.lower().encode()).hexdigest() + ".png")
        if file.is_file() and file.stat().st_size <= 16384:
            icons[key] = base64.b64encode(file.read_bytes()).decode()
    device["icons"] = icons
    return device


def omit_cached(device, index, matches):
    result = dict(device, buckets=dict(device["buckets"]), icons=dict(device.get("icons") or {}))
    for digest in matches:
        field, key = index[digest]
        if key is None:
            result.pop(field, None)
        else:
            del result[field][key]
    return result


def restore_cached(partial, original, index, matches):
    result = dict(partial, buckets=dict(partial["buckets"]), icons=dict(partial.get("icons") or {}))
    for digest in matches:
        if digest not in index:
            raise ResetUpload()
        field, key = index[digest]
        if key is None:
            result[field] = original[field]
        else:
            result[field][key] = original[field][key]
    return result


def resume_cache(server, ident):
    peer = server.handoff.get(ident) or server.peers.get(ident)
    if not peer:
        return {}, {}
    cached = cached_device(server.root, peer)
    return cached, content_index(cached)
