"""Vault reads for the music tool; writes refuse without a write-capable token."""
import os
import unittest
from unittest import mock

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
