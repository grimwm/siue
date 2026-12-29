"""Vault reads for the music tool; writes refuse without a write-capable token."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import urlparse

from support import World
from siue_music.keys import Cache, KeysError
from siue_music.vault import WRITE_TODO, FileVault, Vault, VaultError


class VaultTest(unittest.TestCase):
    def setUp(self):
        self.w = World(self)

    def test_writes_need_a_vault_token_with_write_access(self):
        vault = Vault({})
        with self.assertRaises(VaultError) as e:
            vault.create("t", "API_CREDENTIAL", ["siue-music-api"],
                         [{"id": "credential", "type": "CONCEALED", "label": "credential", "value": "s3cret"}])
        self.assertIn("write access", str(e.exception))
        self.assertIn("TODO", str(e.exception))
        with self.assertRaises(VaultError):
            vault.retitle("x", "y")
        with self.assertRaises(VaultError):
            vault.archive("x")
        self.assertNotIn("s3cret", str(e.exception))

    def test_missing_credentials_are_a_vault_error(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            with self.assertRaises(VaultError) as e:
                Vault({}).check_version()
        self.assertIn("VAULT_TOKEN", str(e.exception))

    def test_api_key_set_replaces_the_old_item_on_the_test_store(self):
        self.w.keys.api_key_set("music-pickup", "a" * 64)
        self.w.keys.api_key_set("music-pickup", "b" * 64)
        items = self.w.op.list_items("siue-music-api")
        self.assertEqual(len(items), 1)
        self.assertEqual(self.w.op.fields(items[0]["id"])["credential"], "b" * 64)
        with self.assertRaises(KeysError):
            self.w.keys.api_key_set("music-pickup", "not hex")
        self.assertEqual(len(self.w.op.list_items("siue-music-api")), 1, "a refused key changes nothing")

    def test_the_cache_is_private_and_forget_removes_it(self):
        cache = Cache(self.w.root / "c" / "siue" / "music.json")
        cache.save({"v": 1, "keys": {}, "api": {}})
        self.assertEqual(os.stat(cache.path).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(cache.path.parent).st_mode & 0o777, 0o700)
        self.assertTrue(cache.forget())
        self.assertFalse(cache.path.exists())

    def test_reads_exact_paths_and_treats_a_previous_notes_key_as_absent(self):
        class Mock(BaseHTTPRequestHandler):
            listed = False
            items = {
                "siue-music-notes-key": {"title": "SIUE music notes key", "fields": {"fingerprint": "a" * 64, "private_key": "cGs="}},
                "siue-music-api-key-publish": {"title": "SIUE music API key: publish", "fields": {"name": "music-publish", "credential": "d" * 64}},
                "siue-music-api-key-pickup": {"title": "SIUE music API key: pickup", "fields": {"name": "music-pickup", "credential": "e" * 64}},
            }

            def log_message(self, *_args):
                return

            def do_GET(self):
                parsed = urlparse(self.path)
                if "list=true" in (parsed.query or "") or parsed.path.rstrip("/") == "/v1/secret/metadata/1password/siue":
                    Mock.listed = True
                    self.send_response(403)
                    self.end_headers()
                    return
                slug = parsed.path.rsplit("/", 1)[-1]
                item = self.items.get(slug)
                if not item:
                    self.send_response(404)
                    self.end_headers()
                    return
                if parsed.path.startswith("/v1/secret/metadata/"):
                    payload = {"data": {"custom_metadata": {"title": item["title"]}}}
                elif parsed.path.startswith("/v1/secret/data/"):
                    payload = {"data": {"data": item["fields"]}}
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Mock)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        vault = Vault({
            "VAULT_TOKEN": "token-for-test",
            "VAULT_ADDR": f"http://127.0.0.1:{server.server_address[1]}",
        })
        keys = vault.list_items("siue-music-key")
        self.assertEqual([item["id"] for item in keys], ["siue-music-notes-key"])
        self.assertEqual(keys[0]["title"], "SIUE music notes key")
        self.assertEqual(vault.fields("siue-music-notes-key")["fingerprint"], "a" * 64)
        apis = vault.list_items("siue-music-api")
        self.assertEqual(sorted(item["id"] for item in apis), ["siue-music-api-key-pickup", "siue-music-api-key-publish"])
        self.assertFalse(Mock.listed)
        with self.assertRaises(VaultError):
            vault.fields("siue-music-notes-key-previous")

    def test_file_vault_round_trip(self):
        path = str(self.w.root / "file-vault.json")
        store = FileVault(path)
        item = store.create("SIUE music API key: pickup", "API_CREDENTIAL", ["siue-music-api"],
                            [{"id": "name", "label": "name", "value": "music-pickup"},
                             {"id": "credential", "label": "credential", "value": "c" * 64}])
        self.assertEqual(store.fields(item)["credential"], "c" * 64)
        self.assertEqual(WRITE_TODO[:4], "TODO")


if __name__ == "__main__":
    unittest.main()
