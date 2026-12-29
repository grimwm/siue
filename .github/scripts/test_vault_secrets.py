"""Vault loader: AppRole login, Cloudflare Access headers, exact paths, no list, masking."""
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import vault_secrets

ROLE = "role-id-for-test"
SECRET = "secret-id-for-test"
CF_ID = "cf-id-for-test"
CF_SECRET = "cf-secret-for-test"
TOKEN = "vault-token-for-test"
BANK = "bank-token-for-test-value-32chars"
SSH = "-----BEGIN OPENSSH PRIVATE KEY-----\ntest-key-bytes\n-----END OPENSSH PRIVATE KEY-----\n"


class MockVault(BaseHTTPRequestHandler):
    items = {
        "crete-config": {"title": "Crete Config", "fields": {"bank-verifier": BANK}},
        "dreamhost-deploys": {"title": "Dreamhost Deploys", "fields": {"private key": SSH}},
        "siue": {"title": "SIUE", "fields": {"username": "wgrim@siue.edu", "password": "login-password-for-test"}},
        "siue-music-studio-config": {"title": "SIUE music studio config", "fields": {"studio-config": '{"people":[]}'}},
    }
    saw_cf = False
    saw_token = False
    listed = False

    def log_message(self, *_args):
        return

    def _deny(self, code=403):
        self.send_response(code)
        self.end_headers()

    def do_POST(self):
        if self.headers.get("CF-Access-Client-Id") != CF_ID or self.headers.get("CF-Access-Client-Secret") != CF_SECRET:
            self._deny()
            return
        MockVault.saw_cf = True
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.path != "/v1/auth/approle/login" or body.get("role_id") != ROLE or body.get("secret_id") != SECRET:
            self._deny(400)
            return
        payload = json.dumps({"auth": {"client_token": TOKEN, "lease_duration": 900}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.headers.get("CF-Access-Client-Id") != CF_ID or self.headers.get("CF-Access-Client-Secret") != CF_SECRET:
            self._deny()
            return
        if self.headers.get("X-Vault-Token") != TOKEN:
            self._deny()
            return
        MockVault.saw_token = True
        parsed = urlparse(self.path)
        if parsed.path.rstrip("/") == "/v1/secret/metadata/1password/siue" or "list=true" in (parsed.query or ""):
            MockVault.listed = True
            self._deny(403)
            return
        if parsed.path.startswith("/v1/secret/metadata/1password/siue/"):
            slug = parsed.path.rsplit("/", 1)[-1]
            item = self.items.get(slug)
            if not item:
                self._deny(404)
                return
            payload = json.dumps({"data": {"custom_metadata": {"title": item["title"]}}}).encode()
        elif parsed.path.startswith("/v1/secret/data/1password/siue/"):
            slug = parsed.path.rsplit("/", 1)[-1]
            item = self.items.get(slug)
            if not item:
                self._deny(404)
                return
            payload = json.dumps({"data": {"data": item["fields"]}}).encode()
        else:
            self._deny(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(payload)


class VaultSecretsTest(unittest.TestCase):
    def setUp(self):
        MockVault.saw_cf = False
        MockVault.saw_token = False
        MockVault.listed = False
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), MockVault)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.env = {
            "VAULT_ROLE_ID": ROLE,
            "VAULT_SECRET_ID": SECRET,
            "CF_ACCESS_CLIENT_ID": CF_ID,
            "CF_ACCESS_CLIENT_SECRET": CF_SECRET,
            "GITHUB_ACTIONS": "true",
        }

    def test_parse_mapping_reads_exact_paths_and_optional(self):
        entries = vault_secrets.parse_mapping(
            "SIUE_USER secret/data/1password/siue/siue#username\n"
            "STUDIO_CONFIG secret/data/1password/siue/siue-music-studio-config#studio-config optional\n"
        )
        self.assertEqual([(e.name, e.slug, e.field, e.optional) for e in entries], [
            ("SIUE_USER", "siue", "username", False),
            ("STUDIO_CONFIG", "siue-music-studio-config", "studio-config", True),
        ])

    def test_load_reads_exact_paths_without_listing(self):
        entries = vault_secrets.parse_mapping(
            "CRETE_BANK_VERIFIER_TOKEN secret/data/1password/siue/crete-config#bank-verifier\n"
            "DREAMHOST_KEY secret/data/1password/siue/dreamhost-deploys#private key\n"
        )
        values = vault_secrets.load(entries, self.env, lambda _v: None, self.base)
        self.assertEqual(values["CRETE_BANK_VERIFIER_TOKEN"], BANK)
        self.assertEqual(values["DREAMHOST_KEY"], SSH)
        self.assertTrue(MockVault.saw_cf and MockVault.saw_token)
        self.assertFalse(MockVault.listed, "the AppRole cannot list; the loader must not try")

    def test_github_env_export_masks_and_keeps_newlines(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "env"
            env_file.write_text("")
            env = {**self.env, "GITHUB_ENV": str(env_file),
                   "VAULT_SECRETS": "DREAMHOST_KEY secret/data/1password/siue/dreamhost-deploys#private key\n"}
            with tempfile.SpooledTemporaryFile(mode="w+") as out, tempfile.SpooledTemporaryFile(mode="w+") as err:
                code = vault_secrets.run(env, out, err, [], self.base)
                self.assertEqual(code, 0)
                written = env_file.read_text()
                self.assertIn("DREAMHOST_KEY<<", written)
                self.assertIn("BEGIN OPENSSH PRIVATE KEY", written)
                out.seek(0)
                logged = out.read()
                self.assertIn("::add-mask::", logged)
                self.assertNotIn(BANK, logged)
                self.assertFalse(MockVault.listed)

    def test_print_mode_writes_only_the_field(self):
        with tempfile.SpooledTemporaryFile(mode="w+") as out, tempfile.SpooledTemporaryFile(mode="w+") as err:
            code = vault_secrets.run(self.env, out, err, ["--path", "crete-config", "--field", "bank-verifier"], self.base)
            self.assertEqual(code, 0)
            out.seek(0)
            self.assertEqual(out.read(), BANK + "\n")
            self.assertFalse(MockVault.listed)

    def test_errors_never_quote_secret_values(self):
        env = {**self.env, "VAULT_ROLE_ID": "wrong"}
        with tempfile.SpooledTemporaryFile(mode="w+") as out, tempfile.SpooledTemporaryFile(mode="w+") as err:
            code = vault_secrets.run(env, out, err, ["--path", "crete-config", "--field", "bank-verifier"], self.base)
            self.assertEqual(code, 1)
            err.seek(0)
            text = err.read()
            self.assertNotIn(BANK, text)
            self.assertNotIn(SECRET, text)
            self.assertIn("Vault login failed", text)

    def test_missing_required_field_fails(self):
        entries = vault_secrets.parse_mapping("SIUE_USER secret/data/1password/siue/siue#no-such-field\n")
        with self.assertRaises(vault_secrets.LoadError) as e:
            vault_secrets.load(entries, self.env, lambda _v: None, self.base)
        self.assertIn("SIUE_USER", str(e.exception))
        self.assertNotIn("login-password-for-test", str(e.exception))

    def test_optional_missing_item_is_empty(self):
        entries = vault_secrets.parse_mapping(
            "STUDIO_CONFIG secret/data/1password/siue/siue-music-studio-config#studio-config optional\n"
        )
        entries = vault_secrets.parse_mapping(
            "NOTES secret/data/1password/siue/siue-music-notes-key#password optional\n"
        )
        values = vault_secrets.load(entries, self.env, lambda _v: None, self.base)
        self.assertEqual(values["NOTES"], "")
        self.assertFalse(MockVault.listed)

    def test_unknown_path_is_refused(self):
        with self.assertRaises(vault_secrets.LoadError) as e:
            vault_secrets.parse_mapping("X secret/data/1password/siue/not-a-siue-item#password\n")
        self.assertIn("cannot read", str(e.exception))


if __name__ == "__main__":
    unittest.main()
