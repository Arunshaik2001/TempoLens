"""Pinned HTTPS client for the same v2 protocol used by the Mac client."""
import base64
import hashlib
import hmac
import http.client
import json
import re
import ssl
import uuid
import zlib

from sync import PORT, MAX_BODY, MAX_EXPANDED, TAILSCALE_RANGE, private_write, vpn_ipv4
from sync_delta import (apply_upload, ResetUpload, cached_device, content_index,
                        omit_cached, restore_cached)


def parse_pairing(code, mode):
    try:
        encoded = code.strip()
        if len(encoded) > 2048 or not encoded.startswith("tl1."):
            raise ValueError
        data = json.loads(base64.b64decode(encoded[4:] + "=" * (-len(encoded) % 4),
                                           altchars=b"-_", validate=True))
    except (ValueError, TypeError, RecursionError):
        raise ValueError("Invalid pairing code. Copy the full code from the server.") from None
    return validate_pairing(data, mode)


def load_pairing(path, mode):
    return validate_pairing(json.loads(path.read_text()), mode)


def validate_pairing(data, mode):
    try:
        host = vpn_ipv4(data["host"])
        if (data["port"] != PORT or not re.fullmatch("[0-9a-f]{64}", data["fingerprint"])
                or not re.fullmatch("[A-Za-z0-9_-]{32,128}", data["token"])):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError("Invalid pairing code. Copy the full code from the server.") from None
    if mode not in ("local", "tailscale", "vpn") or data.get("transport", "local") != mode:
        raise ValueError("Select the same network mode as the server.")
    if (mode == "tailscale" and host not in TAILSCALE_RANGE) or (mode == "local" and host in TAILSCALE_RANGE):
        raise ValueError("Check the server’s network address.")
    ident = str(uuid.UUID(str(data["resumeID"]))) if data.get("resumeID") else None
    return dict(host=str(host), port=PORT, transport=mode, fingerprint=data["fingerprint"],
                token=data["token"], resumeID=ident)


def exchange(pair, message):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    # The private CA is unknown. Pin the exact certificate before sending any data.
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(pair["host"], pair["port"], timeout=40, context=context)
    conn.auto_open = False
    try:
        conn.connect()
        fingerprint = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
        if not hmac.compare_digest(pair["fingerprint"], fingerprint):
            raise ValueError("Server certificate changed. Check the server and pair again.")
        body = zlib.compress(json.dumps(message, separators=(",", ":")).encode())
        conn.request("POST", "/sync", body, {"Content-Type": "application/json",
                     "Content-Encoding": "deflate", "Accept-Encoding": "gzip",
                     "Authorization": "Bearer " + pair["token"]})
        response = conn.getresponse()
        if response.status == 409:
            raise ResetUpload()
        if response.status == 403:
            raise ValueError("Pairing rejected. Check the network or copy a fresh code.")
        if response.status != 200 or response.getheader("Content-Encoding") != "gzip":
            raise ValueError("Unexpected sync response.")
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        raw = decoder.decompress(response.read(MAX_BODY + 1), MAX_EXPANDED + 1)
        if len(raw) > MAX_EXPANDED or not decoder.eof or decoder.unused_data:
            raise ValueError("Invalid sync response.")
        return json.loads(raw)
    finally:
        conn.close()


def hashes(items):
    return {k: hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest() for k, v in items.items()}


def resume_exchange(pair, upload, cache, root):
    """Reconcile a new direction without treating an old server cursor as valid."""
    ident = pair["resumeID"].lower()
    if ident == upload["id"].lower():
        raise ValueError("Choose a different device.")
    index = content_index(upload)
    offer = exchange(pair, {"version": 2, "probe": {"id": upload["id"], "hashes": list(index)}})
    matches = offer["matches"]
    partial = omit_cached(upload, index, matches)
    old = cached_device(root, cache[ident]) if ident in cache else {}
    known = content_index(old) if old else {}
    response = exchange(pair, {"version": 2, "device": partial, "reuse": matches, "known": list(known)})
    for n, patch in enumerate(response["devices"]):
        if patch["id"] == ident:
            response["devices"][n] = restore_cached(patch, old, known, response.pop("matched", []))
            return response
    raise ValueError("Server identity changed. Copy a new pairing code.")


def sync_once(server, pair, handoff=None):
    """Commit the cursor only after all downloaded patches have been persisted."""
    path = server.root / "client-baseline.json"
    previous = json.loads(path.read_text()) if path.exists() else {}
    device = server.snapshot()
    ident = device["id"].lower()
    if ((handoff is not None and pair.get("resumeID")) or previous.get("fingerprint") != pair["fingerprint"] or previous.get("id") != ident
            or not set(previous.get("peers", [])).issubset(server.peers)):
        previous = {}
    current = dict(id=ident, fingerprint=pair["fingerprint"], inventory=device.get("inventory", []),
                   buckets=hashes(device["buckets"]), icons=hashes(device.get("icons", {})),
                   token=uuid.uuid4().hex)
    for attempt in range(2):
        upload = dict(id=ident, name=device["name"], platform=device["platform"],
                      base=previous.get("token"), next=current["token"], reset=not previous)
        for field, deleted in (("buckets", "deleted"), ("icons", "removedIcons")):
            old = previous.get(field, {})
            upload[field] = {k: v for k, v in device.get(field, {}).items() if old.get(k) != current[field][k]}
            upload[deleted] = list(old.keys() - current[field].keys())
        if previous.get("inventory") != current["inventory"]:
            upload["inventory"] = current["inventory"]
        try:
            if not previous and pair.get("resumeID"):
                cache = handoff if handoff is not None else server.peers
                result = resume_exchange(pair, upload, cache, getattr(server, "icon_dir", server.root / "Icons").parent)
            else:
                result = exchange(pair, dict(version=2, cursor=previous.get("cursor"), device=upload))
            break
        except ResetUpload:
            if attempt:
                raise ValueError("Server rejected the sync baseline.") from None
            previous = {}
    if result["version"] != 2 or not isinstance(result["cursor"], dict):
        raise ValueError("Unsupported sync version.")
    current["cursor"] = result["cursor"]
    peers = set(server.peers) if result["reset"] else set(previous.get("peers", []))
    with server.lock:
        incoming = {str(uuid.UUID(d["id"])) for d in result["devices"]}
        if ident in incoming:
            raise ValueError("Choose a different device.")
        removed = peers - incoming if result["reset"] else peers.intersection(result["removedDevices"])
        for patch in result["devices"]:
            peer = str(uuid.UUID(patch["id"]))
            base = server.peers.get(peer, {}).get("_uploadToken")
            if not patch["reset"] and not base:
                path.unlink(missing_ok=True)
                raise ValueError("Refreshing device history. Sync again.")
            apply_upload(server, dict(patch, base=base, next=uuid.uuid4().hex))
        for peer in removed:
            server.peer_store.forget(peer)
            server.peers.pop(peer, None)
            server.sync_times.pop(peer, None)
        current["peers"] = sorted((peers - removed) | incoming)
        private_write(path, current)
    for peer in current["peers"]:
        server.record_success(peer)
