import base64
import copy
import gzip
import http.client
import json
from pathlib import Path
import ssl
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps/ubuntu"))
import sync
from sync_delta import Publisher


def bucket(seconds):
    return {"day": "2026-12-18", "hour": 10, "kind": "site", "id": "example.com",
            "name": "example.com", "system": False, "foreground": seconds, "background": 0}


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.ident = str(uuid.uuid4())
        self.local = {"id": str(uuid.uuid4()), "name": "Ubuntu", "platform": "Ubuntu",
                      "buckets": {"one": bucket(10)}, "icons": {}, "inventory": []}
        self.servers = []
        original = sync.http.server.ThreadingHTTPServer
        class LoopbackServer(original):
            def __init__(self, address, handler):
                super().__init__(("127.0.0.1", 0), handler)
        self.patch = patch.object(sync.http.server, "ThreadingHTTPServer", LoopbackServer)
        self.patch.start()
        self.start()

    def start(self):
        self.server = sync.SyncServer(self.root, lambda: copy.deepcopy(self.local))
        self.server.start()
        self.servers.append(self.server)

    def tearDown(self):
        for server in self.servers: server.close()
        self.patch.stop()
        self.temp.cleanup()

    def send(self, token, base=None, reset=False, cursor=None, buckets=None, deleted=None, icons=None):
        device = {"id": self.ident, "name": "Mac", "platform": "Mac", "next": token,
                  "base": base, "reset": reset, "buckets": buckets or {}, "deleted": deleted or [],
                  "icons": icons or {}, "removedIcons": []}
        message = {"version": 2, "cursor": cursor, "device": device}
        body = zlib.compress(json.dumps(message).encode())
        conn = http.client.HTTPSConnection("127.0.0.1", self.server.server.server_port,
                                           context=ssl._create_unverified_context())
        conn.request("POST", "/sync", body, {"Authorization": "Bearer " + self.server.token,
                                             "Content-Encoding": "deflate"})
        response = conn.getresponse()
        raw = response.read()
        status = response.status
        result = json.loads(gzip.decompress(raw)) if status == 200 else None
        conn.close()
        return status, result

    def test_interval_payload_survives_delta(self):
        value = dict(bucket(20), spans=[{"start": 100.0, "end": 120.0, "foreground": True}])
        status, response = self.send("a", reset=True, buckets={"interval": value})
        self.assertEqual(status, 200)
        self.assertEqual(self.server.peers[self.ident]["buckets"]["interval"], value)
        self.server.stop()
        self.start()
        self.assertEqual(self.server.peers[self.ident]["buckets"]["interval"]["spans"], value["spans"])
        self.assertEqual(self.send("b", base="a", cursor=response["cursor"])[0], 200)

    def test_last_sync(self):
        self.assertIsNone(self.server.last_success())
        self.assertEqual(self.send("a", reset=True)[0], 200)
        self.server.stop()
        first = self.server.last_success()
        self.assertIsNotNone(first)
        self.start()
        self.assertEqual(self.server.last_success(), first)
        self.assertEqual(self.send("b", base="invalid")[0], 409)
        self.assertEqual(self.server.last_success(), first)
        self.assertEqual(self.send("a", base="a")[0], 200)
        self.server.stop()
        self.assertGreater(self.server.last_success(), first)
        self.server.forget(self.ident)
        self.assertIsNone(self.server.last_success())

    def test_delta_recovery_and_restart(self):
        png = base64.b64encode(bytes.fromhex("89504e470d0a1a0a") + b"test").decode()
        status, first = self.send("a", reset=True, buckets={"one": bucket(20)}, icons={"example.com": png})
        self.assertEqual(status, 200)
        self.assertTrue(first["reset"])
        self.assertEqual(first["devices"][0]["buckets"]["one"]["foreground"], 10)
        cursor = first["cursor"]
        status, unchanged = self.send("a", base="a", cursor=cursor)
        self.assertEqual(status, 200)
        self.assertEqual(unchanged["devices"], [])
        self.local["buckets"]["one"] = bucket(30)
        status, changed = self.send("b", base="a", cursor=cursor, buckets={"two": bucket(5)})
        self.assertEqual(changed["devices"][0]["buckets"]["one"]["foreground"], 30)
        self.assertEqual(self.server.peers[self.ident]["buckets"]["two"]["foreground"], 5)
        # A lost acknowledgement can be replayed without applying a second time.
        self.assertEqual(self.send("b", base="a", cursor=cursor)[0], 200)
        self.assertEqual(self.send("c", base="a", cursor=cursor)[0], 409)
        self.server.stop()
        self.start()
        status, restarted = self.send("c", base="b", cursor=changed["cursor"], deleted=["two"])
        self.assertEqual(status, 200)
        self.assertFalse(restarted["reset"])
        self.assertEqual(restarted["devices"], [])
        self.assertNotIn("two", self.server.peers[self.ident]["buckets"])
        self.assertIn("one", self.server.peers[self.ident]["buckets"])
        self.server.forget(self.ident)
        self.assertEqual(self.send("d", base="c", cursor=restarted["cursor"])[0], 409)

    def test_peer_icons_are_only_sent_when_changed(self):
        icon = base64.b64encode(bytes.fromhex("89504e470d0a1a0a") + b"x").decode()
        self.send("a", reset=True, icons={"example.com": icon})
        first_id = self.ident
        self.ident = str(uuid.uuid4())
        _, first = self.send("b", reset=True)
        peer = next(p for p in first["devices"] if p["id"] == first_id)
        self.assertEqual(peer["icons"]["example.com"], icon)
        _, second = self.send("b", base="b", cursor=first["cursor"])
        self.assertEqual(second["devices"], [])
        self.ident = first_id
        new_icon = base64.b64encode(bytes.fromhex("89504e470d0a1a0a") + b"y").decode()
        self.send("c", base="a", icons={"example.com": new_icon})
        self.ident = next(i for i in self.server.peers if i != first_id)
        _, third = self.send("b", base="b", cursor=second["cursor"])
        peer = next(p for p in third["devices"] if p["id"] == first_id)
        self.assertEqual(peer["icons"], {"example.com": new_icon})

    def test_icon_changes_and_deletions(self):
        icon = base64.b64encode(bytes.fromhex("89504e470d0a1a0a") + b"x").decode()
        self.local["icons"] = {"example.com": icon}
        _, first = self.send("a", reset=True)
        self.assertIn("example.com", first["devices"][0]["icons"])
        self.local["icons"] = {}
        del self.local["buckets"]["one"]
        _, second = self.send("a", base="a", cursor=first["cursor"])
        self.assertEqual(second["devices"][0]["removedIcons"], ["example.com"])
        self.assertEqual(second["devices"][0]["deleted"], ["one"])

if __name__ == "__main__":
    unittest.main()
