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
from sync import SyncServer, local_address, vpn_ipv4, TAILSCALE_RANGE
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

    def publish():
        with server.lock:
            devices = [public_device(d) for d in server.peers.values()]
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
