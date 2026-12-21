"""TempoLens Mac server process. Private pipes carry snapshots, never command-line secrets."""
import json
import os
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sync import private_write, SyncServer, local_address, vpn_ipv4, TAILSCALE_RANGE
from sync_delta import public_device


def mac_tail_address():
    output = subprocess.check_output(["/sbin/ifconfig"], text=True, timeout=5)
    for ip in re.findall(r"\binet (100\.[0-9.]+)\s", output):
        try:
            if vpn_ipv4(ip) in TAILSCALE_RANGE:
                return ip
        except ValueError:
            continue
    raise ValueError("Connect Tailscale on this Mac, then try again.")


def main(root):
    os.umask(0o077)
    config = json.loads(sys.stdin.readline())
    history = root / "remote.json"
    cached = json.loads(history.read_text()) if history.exists() else {}
    if "upload" in config:
        # One role-change exchange. Swift commits the reconstructed response
        # to its usual delta store and handles all subsequent syncs directly.
        from sync_client import resume_exchange, validate_pairing
        pair = validate_pairing(config["pair"], config["pair"].get("transport", "local"))
        result = resume_exchange(pair, config["upload"], cached, root)
        print(json.dumps(result, separators=(",", ":")), flush=True)
        return
    mode = config["transport"]
    host = config.get("address", "").strip()
    if not host:
        host = mac_tail_address() if mode == "tailscale" else local_address() if mode == "local" else ""
    address = vpn_ipv4(host)
    if mode == "local" and address in TAILSCALE_RANGE:
        raise ValueError("Enter this Mac’s local network IPv4 address.")
    replies = queue.Queue()
    output = threading.Lock()

    def emit(**event):
        with output:
            print(json.dumps(event, separators=(",", ":")), flush=True)

    def snapshot():
        # The server serializes snapshots under its peer lock.
        ticket = uuid.uuid4().hex
        emit(request=ticket)
        try:
            while True:
                response = replies.get(timeout=30)
                if response["request"] == ticket:
                    return response["device"]
        except queue.Empty:
            raise ValueError("Snapshot timed out.") from None

    server = SyncServer(root, snapshot)
    server.device_id = config.get("deviceID")
    server.handoff = cached
    saved_ids = set(cached)

    def publish():
        with server.lock:
            visible = {**server.peers, **server.handoff}
            devices = [public_device(d) for d in visible.values()]
            if saved_ids != set(server.handoff):
                # The server SQLite store now owns the refreshed device.
                private_write(history, server.handoff)
                saved_ids.intersection_update(server.handoff)
        emit(devices=devices, completed=server.last_success())

    server.on_sync = publish
    server.start(mode, tail_ip=host, vpn_host=host, vpn_peer=config.get("peer"))
    try:
        emit(code=server.pairing_code(host), address=host)
        publish()
        for line in sys.stdin:
            command = json.loads(line)
            if "request" in command:
                replies.put(command)
            elif command.get("reset"):
                server.rotate_token()
                emit(code=server.pairing_code(host), address=host)
    finally:
        server.stop()


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]))
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"error": str(error)}), flush=True)
