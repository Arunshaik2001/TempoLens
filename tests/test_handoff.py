import base64
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/ubuntu"))
import sync
import sync_client


def device(platform):
    icon = base64.b64encode(b"\x89PNG\r\n\x1a\n" + platform.encode()).decode()
    return {"id": str(uuid.uuid4()), "name": platform, "platform": platform,
            "inventory": [{"id": platform, "name": "Example", "system": False}],
            "icons": {"app:" + platform: icon},
            "buckets": {"old": {"foreground": 31, "kind": "app", "id": platform},
                        "today": {"foreground": 10}, "deleted": {"foreground": 2}}}


class HandoffTests(unittest.TestCase):
    def test_round_trip_on_real_tls(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        original = sync.http.server.ThreadingHTTPServer

        class Loopback(original):
            def __init__(self, address, handler):
                super().__init__(("127.0.0.1", 0), handler)

        ubuntu, mac = device("Ubuntu"), device("Mac")
        def host(local, cache):
            server = sync.SyncServer(root / local["platform"], lambda: copy.deepcopy(local))
            server.device_id = local["id"]
            server.handoff = cache
            with patch.object(sync.http.server, "ThreadingHTTPServer", Loopback):
                server.start()
            self.addCleanup(server.close)
            pair = sync_client.parse_pairing(server.pairing_code("192.168.1.1"), "local")
            pair.update(host="127.0.0.1", port=server.server.server_port)
            return server, pair

        def client(local):
            store = sync.SyncServer(root / local["platform"] / "client", lambda: copy.deepcopy(local))
            self.addCleanup(store.close)
            store.icon_dir = store.root.parent / "Icons"
            return store

        sent = []
        exchange = sync_client.exchange
        def record(pair, message):
            response = exchange(pair, message)
            sent.append((copy.deepcopy(message), copy.deepcopy(response)))
            return response

        def assert_transfer(keys):
            request, response = sent[-1]
            for side in (request["device"], response["devices"][0]):
                self.assertEqual(set(side["buckets"]), keys)
                self.assertEqual(side["icons"], {})
                self.assertNotIn("inventory", side)

        with patch.object(sync_client, "exchange", record):
            pc, code = host(ubuntu, {})
            laptop = client(mac)
            sync_client.sync_once(laptop, code)
            pc.stop()
            for local in (ubuntu, mac):
                local["buckets"]["old"]["foreground"] = 31.0
                local["buckets"]["today"]["foreground"] += 5
                local["buckets"]["offline"] = {"foreground": 6}
                del local["buckets"]["deleted"]
            mac_server, code = host(mac, laptop.peers.copy())
            new_client = client(ubuntu)
            sync_client.sync_once(new_client, code, pc.peers)
            assert_transfer({"today", "offline"})
            self.assertEqual(new_client.peers[mac["id"]]["buckets"], mac["buckets"])
            self.assertEqual(mac_server.peers[ubuntu["id"]]["buckets"], ubuntu["buckets"])
            sync_client.sync_once(client(ubuntu), code)
            self.assertEqual(sent[-1][1]["devices"], [])
            self.assertEqual(sent[-1][0]["device"]["buckets"], {})
            mac_server.stop()
            pc, code = host(ubuntu, new_client.peers.copy())
            sync_client.sync_once(client(mac), code, mac_server.peers)
            assert_transfer(set())
            self.assertEqual(pc.peers[mac["id"]]["buckets"], mac["buckets"])

    def test_mac_client_helper_preserves_cache_on_failure_and_retries(self):
        import shutil
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = Path(__file__).resolve().parents[1] / "apps"
            for name in ("ubuntu/sync.py", "ubuntu/sync_delta.py", "ubuntu/sync_client.py",
                         "macos/scripts/sync_host.py"):
                shutil.copy(source / name, root)
            pc, mac = device("Ubuntu"), device("Mac")
            pc["icons"] = {}
            mac["icons"] = {}
            history = root / "remote.json"
            history.write_text(json.dumps({pc["id"]: pc}))
            original = sync.http.server.ThreadingHTTPServer
            class Loopback(original):
                def __init__(self, address, handler):
                    super().__init__(("127.0.0.1", 0), handler)
            server = sync.SyncServer(root / "server", lambda: pc)
            server.device_id = pc["id"]
            server.handoff = {mac["id"]: mac}
            with patch.object(sync.http.server, "ThreadingHTTPServer", Loopback):
                server.start()
            try:
                pair = sync_client.parse_pairing(server.pairing_code("192.168.0.8"), "local")
                runner = root / "launch.py"
                runner.write_text("""
import pathlib, sys
root = pathlib.Path(__file__).parent
sys.path.insert(0, str(root))
import sync_host, sync_client
real = sync_client.exchange
def redirect(pair, message):
    result = real(dict(pair, host="127.0.0.1", port=int(sys.argv[1])), message)
    if "device" in message:
        assert not message["device"]["buckets"]
        assert not result["devices"][0]["buckets"]
    return result
sync_client.exchange = redirect
try:
    sync_host.main(root)
except ValueError:
    print('{"error": "rejected"}')
""")
                def run(code):
                    data = dict(pair=code, upload=dict(mac, reset=True, next="test", deleted=[], removedIcons=[]))
                    return json.loads(subprocess.check_output(
                        [sys.executable, "-I", str(runner), str(server.server.server_port)],
                        input=json.dumps(data) + "\n", text=True, timeout=10))
                self.assertIn("error", run(dict(pair, token="a" * 43)))
                self.assertEqual(json.loads(history.read_text())[pc["id"]], pc)
                self.assertFalse(server.peers)
                result = run(pair)
                self.assertEqual(result["devices"][0]["buckets"], pc["buckets"])
                self.assertEqual(server.peers[mac["id"]]["buckets"], mac["buckets"])
            finally:
                server.close()
