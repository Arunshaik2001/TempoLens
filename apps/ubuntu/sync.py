"""Local, pinned TLS sync endpoint. Only explicitly paired clients can read or write."""
import base64
import hashlib
import gzip
import zlib
import hmac
import http.server
import ipaddress
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import ssl
import subprocess
import threading
import time
import uuid

PORT = 47832
MAX_BODY = 128 * 1024 * 1024
MAX_EXPANDED = 512 * 1024 * 1024
TAILSCALE_RANGE = ipaddress.ip_network("100.64.0.0/10")
VPN_RANGES = tuple(ipaddress.ip_network(net) for net in
                   ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10"))

def vpn_ipv4(value):
    """Accept only explicit private/shared IPv4 addresses for a custom VPN."""
    try:
        address = ipaddress.ip_address((value or "").strip())
    except ValueError:
        raise ValueError("Enter a valid VPN IPv4 address.") from None
    if address.version != 4 or not any(address in network for network in VPN_RANGES):
        raise ValueError("Use a private or shared VPN IPv4 address.")
    return address


def tailscale_address():
    """Return the local Tailscale IPv4 address when the client is connected."""
    try:
        result = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True,
                                timeout=3, check=True)
        for line in result.stdout.splitlines():
            address = ipaddress.ip_address(line.strip())
            if address.version == 4 and address in TAILSCALE_RANGE:
                return str(address)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def private_write(path, value):
    path = Path(path)
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as out:
            json.dump(value, out, separators=(",", ":"))
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)

def local_address():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"

class SyncServer:
    def __init__(self, root, snapshot):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.snapshot = snapshot
        self.server = None
        self.thread = None
        self.transport = "local"
        self.bind_host = None
        self.allowed_peer = None
        self.lock = threading.Lock()
        from sync_delta import Publisher, PeerStore
        self.publisher = Publisher(self.root / "sync-index.sqlite")
        self.peer_file = self.root / "peers.json"
        legacy = json.loads(self.peer_file.read_text()) if self.peer_file.exists() else {}
        self.peer_store = PeerStore(self.root / "sync-peers.sqlite", legacy)
        self.peers = self.peer_store.load()
        self.sync_times = self.peer_store.sync_times()
        self.on_sync = None
        self.handoff = {}  # Local-only cache. Never publish peers solely because they are cached.
        self.device_id = None

    def record_success(self, ident):
        with self.lock:
            if ident not in self.peers:
                return
            completed = time.time()
            self.sync_times[ident] = completed
            try:
                self.peer_store.record_sync(ident, completed)
            except sqlite3.Error:
                # The response was already sent. Keep the session timestamp.
                pass
        if self.on_sync:
            self.on_sync()

    def last_success(self):
        with self.lock:
            return max(self.sync_times.values(), default=None)

    def start(self, transport="local", tail_ip=None, vpn_host=None, vpn_peer=None):
        if self.server:
            return
        if transport not in ("local", "tailscale", "vpn"):
            raise ValueError("Unknown sync transport")
        allowed_peer = None
        if transport == "vpn":
            bind_host = str(vpn_ipv4(vpn_host))
            allowed_peer = vpn_ipv4(vpn_peer)
            if str(allowed_peer) == bind_host:
                raise ValueError("The two devices need different VPN addresses.")
        else:
            bind_host = "0.0.0.0" if transport == "local" else (tail_ip or tailscale_address())
        if transport == "tailscale" and bind_host:
            address = ipaddress.ip_address(bind_host)
            if address.version != 4 or address not in TAILSCALE_RANGE:
                raise ValueError("Invalid Tailscale IPv4 address")
        if not bind_host:
            raise RuntimeError("Tailscale is unavailable. Install it, sign in, and connect Ubuntu first.")
        self.transport = transport
        self.bind_host = bind_host
        self.allowed_peer = allowed_peer
        cert, key = self.root / "sync-cert.pem", self.root / "sync-key.pem"
        if not cert.exists() or not key.exists():
            old = os.umask(0o077)
            try:
                subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                                "-days", "3650", "-subj", "/CN=TempoLens",
                                "-keyout", str(key), "-out", str(cert)],
                               check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            finally:
                os.umask(old)
        token_file = self.root / "sync-token.json"
        if token_file.exists():
            self.token = json.loads(token_file.read_text())["token"]
        else:
            self.token = secrets.token_urlsafe(32)
            private_write(token_file, {"token": self.token})
        parent = self
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass
            def reply(self, response):
                body = gzip.compress(json.dumps(response, separators=(",", ":")).encode(), compresslevel=5)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def do_POST(self):
                try:
                    address = ipaddress.ip_address(self.client_address[0])
                    if parent.transport == "tailscale":
                        allowed = address.version == 4 and address in TAILSCALE_RANGE
                    elif parent.transport == "vpn":
                        allowed = address == parent.allowed_peer
                    else:
                        allowed = address.is_private or address.is_loopback
                    if not allowed:
                        self.send_error(403); return
                    if self.path != "/sync" or not hmac.compare_digest(
                        self.headers.get("Authorization", ""), "Bearer " + parent.token):
                        self.send_error(403); return
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size <= MAX_BODY:
                        self.send_error(413); return
                    self.connection.settimeout(20)
                    encoding = self.headers.get("Content-Encoding", "identity").lower()
                    if encoding == "identity" and size > 32 * 1024 * 1024:
                        self.send_error(413); return
                    raw = self.rfile.read(size)
                    if encoding == "deflate":
                        decoder = zlib.decompressobj()
                        raw = decoder.decompress(raw, MAX_EXPANDED + 1)
                        if len(raw) > MAX_EXPANDED or not decoder.eof or decoder.unused_data:
                            self.send_error(413); return
                    elif encoding != "identity":
                        self.send_error(415); return
                    message = json.loads(raw)
                    if message.get("version") == 2 and "probe" in message:
                        from sync_delta import resume_cache
                        ident = str(uuid.UUID(message["probe"]["id"]))
                        with parent.lock:
                            _, index = resume_cache(parent, ident)
                            matches = list(index.keys() & set(message["probe"]["hashes"]))
                        self.reply({"matches": matches})
                        return
                    if message.get("version") == 2:
                        from sync_delta import apply_upload, published_peers, ResetUpload
                        try:
                            with parent.lock:
                                upload = message["device"]
                                if "reuse" in message:
                                    from sync_delta import resume_cache, restore_cached
                                    if not upload.get("reset") or message.get("cursor") is not None:
                                        raise ValueError("Handoff requires a new baseline")
                                    peer = str(uuid.UUID(upload["id"]))
                                    cached, index = resume_cache(parent, peer)
                                    upload = restore_cached(upload, cached, index, message["reuse"])
                                ident = apply_upload(parent, upload)
                                parent.handoff.pop(ident, None)
                                devices = [parent.snapshot(), *published_peers(parent, None)]
                                parent.publisher.refresh(devices)
                                response = parent.publisher.changes(message.get("cursor"), ident)
                                if "reuse" in message:
                                    from sync_delta import content_index, omit_cached
                                    known = set(message.get("known", []))
                                    for n, patch in enumerate(response["devices"]):
                                        if patch["id"] != devices[0]["id"].lower(): continue
                                        index = content_index(patch)
                                        matches = list(index.keys() & known)
                                        response["devices"][n] = omit_cached(patch, index, matches)
                                        response["matched"] = matches
                        except ResetUpload:
                            self.send_error(409); return
                        self.reply(response)
                        parent.record_success(ident)
                        return
                    device = message["device"]
                    device["id"] = str(uuid.UUID(device["id"])).lower()
                    if not isinstance(device.get("buckets"), dict) or not isinstance(device.get("name"), str):
                        raise ValueError("Invalid device")
                    icons = device.pop("icons", {})
                    if isinstance(icons, dict):
                        icon_dir = parent.root / "Icons"
                        icon_dir.mkdir(exist_ok=True, mode=0o700)
                        for domain, encoded in list(icons.items())[:300]:
                            try:
                                if not isinstance(domain, str) or len(domain) > 253 or len(encoded) > 22000: continue
                                image = base64.b64decode(encoded, validate=True)
                                if not image.startswith(bytes.fromhex("89504e470d0a1a0a")) or len(image) > 16384: continue
                                path = icon_dir / (hashlib.sha256(domain.lower().encode()).hexdigest() + ".png")
                                if not path.exists() or path.read_bytes() != image:
                                    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
                                    tmp.write_bytes(image)
                                    tmp.replace(path)
                            except (ValueError, TypeError, OSError):
                                continue
                    device["name"] = device["name"][:100]
                    device["platform"] = str(device.get("platform", "Mac"))[:30]
                    with parent.lock:
                        parent.handoff.pop(device["id"], None)
                        parent.peers[device["id"]] = device
                        parent.peer_store.save(device, reset=True, buckets=device["buckets"], deleted=[])
                        from sync_delta import public_device
                        peers = [public_device(p) for k, p in parent.peers.items() if k != device["id"]]
                    body = json.dumps({"devices": [parent.snapshot(), *peers]}, separators=(",", ":")).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    parent.record_success(device["id"])
                except sqlite3.Error:
                    try: self.send_error(500)
                    except OSError: pass
                except (ValueError, KeyError, TypeError, OSError, AttributeError, zlib.error):
                    try: self.send_error(400)
                    except OSError: pass
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(cert, key)
        server = http.server.ThreadingHTTPServer((bind_host, PORT), Handler)
        server.daemon_threads = True
        server.socket = context.wrap_socket(server.socket, server_side=True)
        self.server = server
        self.thread = threading.Thread(target=lambda: server.serve_forever(poll_interval=0.1), daemon=True)
        self.thread.start()

    def pairing_code(self, host):
        cert = (self.root / "sync-cert.pem").read_text()
        fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert)).hexdigest()
        value = json.dumps({"host": host, "port": PORT, "fingerprint": fingerprint,
                            "token": self.token, "transport": self.transport, "resumeID": self.device_id}, separators=(",", ":")).encode()
        return "tl1." + base64.urlsafe_b64encode(value).decode().rstrip("=")

    def rotate_token(self):
        with self.lock:
            self.token = secrets.token_urlsafe(32)
            private_write(self.root / "sync-token.json", {"token": self.token})

    def forget(self, ident):
        with self.lock:
            self.peers.pop(ident, None)
            self.sync_times.pop(ident, None)
            self.peer_store.forget(ident)

    def close(self):
        """Release persistent stores when this instance will no longer be reused."""
        self.stop()
        self.publisher.db.close()
        self.peer_store.db.close()

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
            self.bind_host = None
