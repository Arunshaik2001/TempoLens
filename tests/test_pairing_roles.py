import base64
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/ubuntu"))
import sync
import sync_client


class PairingRoles(unittest.TestCase):
    def test_reject_invalid_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = sync.SyncServer(tmp, lambda: {})
            server.token = "a" * 43
            Path(tmp, "sync-cert.pem").write_text(sync.ssl.DER_cert_to_PEM_cert(b"test"))
            for host in ("127.0.0.1", "example.com", "0.0.0.0", "100.68.0.1"):
                with self.assertRaises(ValueError):
                    sync_client.parse_pairing(server.pairing_code(host), "local")
            code = server.pairing_code("192.168.1.20")
            with self.assertRaises(ValueError):
                sync_client.parse_pairing(code, "vpn")
            self.assertEqual(sync_client.parse_pairing(code, "local")["host"], "192.168.1.20")
            server.close()

    def test_mac_helper_and_ubuntu_client(self):
        # Run the bundled helper in isolation with a loopback-only ephemeral listener.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in ("apps/ubuntu/sync.py", "apps/ubuntu/sync_delta.py", "apps/ubuntu/sync_client.py", "apps/macos/scripts/sync_host.py"):
                shutil.copy(ROOT / path, root)
            launcher = root / "runner.py"
            launcher.write_text("""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import sync_host, sync
class Loopback(sync.http.server.ThreadingHTTPServer):
    def __init__(self, address, handler):
        super().__init__(("127.0.0.1", 0), handler)
        print(self.server_port, flush=True)
sync.http.server.ThreadingHTTPServer = Loopback
sync_host.main(pathlib.Path(sys.argv[1]))
""")
            local = dict(id=str(uuid.uuid4()), name="PC", platform="Ubuntu", buckets={}, inventory=[],
                         icons={"example.com": base64.b64encode(b"\x89PNG\r\n\x1a\nfixture").decode()})
            remote = dict(id=str(uuid.uuid4()), name="Laptop", platform="Mac", buckets={"a": {"foreground": 10}})
            client = sync.SyncServer(root / "client", lambda: local)
            with subprocess.Popen([sys.executable, "-I", str(launcher), str(root / "mac")],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
                def send(**data):
                    print(json.dumps(data), file=proc.stdin, flush=True)
                def read():
                    return json.loads(proc.stdout.readline())
                try:
                    send(transport="local", address="192.168.1.21", deviceID=remote["id"])
                    port = read()
                    pair = sync_client.parse_pairing(read()["code"], "local")
                    pair.update(host="127.0.0.1", port=port)
                    self.assertEqual(read()["devices"], [])
                    with self.assertRaisesRegex(ValueError, "certificate"):
                        sync_client.sync_once(client, dict(pair, fingerprint="0" * 64))
                    with ThreadPoolExecutor(1) as pool, patch.object(sync_client, "exchange", wraps=sync_client.exchange) as exchange:
                        for n in range(3):
                            if n == 1:
                                client.close()
                                client = sync.SyncServer(root / "client", lambda: local)
                            if n == 2:
                                remote["buckets"] = {}
                                local["icons"] = {}
                            task = pool.submit(sync_client.sync_once, client, pair)
                            send(request=read()["request"], device=remote)
                            task.result(timeout=10)
                            event = read()
                            self.assertEqual(event["devices"][0]["id"], local["id"])
                            self.assertEqual(client.peers[remote["id"]]["buckets"], remote["buckets"])
                            upload = exchange.call_args.args[1]["device"]
                            self.assertEqual(bool(upload["icons"]), n == 0)
                            self.assertEqual(bool(upload["removedIcons"]), n == 2)
                            self.assertEqual(upload["reset"], n == 0)
                    send(reset=True)
                    self.assertNotEqual(sync_client.parse_pairing(read()["code"], "local")["token"], pair["token"])
                    with self.assertRaisesRegex(ValueError, "rejected"):
                        sync_client.sync_once(client, pair)
                finally:
                    client.close()
                    proc.stdin.close()
                    proc.wait(timeout=8)
