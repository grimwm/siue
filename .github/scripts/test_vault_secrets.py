"""Vault loader: AppRole login, Cloudflare Access headers, title matching, masking, no secret values in errors."""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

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
        if parsed.path == "/v1/secret/metadata/1password/siue" and parse_qs(parsed.query).get("list") == ["true"]:
            payload = json.dumps({"data": {"keys": list(self.items)}}).encode()
        elif parsed.path.startswith("/v1/secret/metadata/1password/siue/"):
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
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), MockVault)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.env = {
            "VAULT_ROLE_ID": ROLE,
            "VAULT_SECRET_ID": SECRET,
            "CF_ACCESS_CLIENT_ID": CF_ID,
            "CF_ACCESS_CLIENT_SECRET": CF_SECRET,
            "GITHUB_ACTIONS": "true",
        }

    def test_parse_mapping_reads_titles_and_optional(self):
        entries = vault_secrets.parse_mapping(
            "SIUE_USER title=SIUE#username\nSTUDIO_CONFIG title=SIUE music studio config#studio-config optional\n"
        )
        self.assertEqual([(e.name, e.title, e.field, e.optional) for e in entries], [
            ("SIUE_USER", "SIUE", "username", False),
            ("STUDIO_CONFIG", "SIUE music studio config", "studio-config", True),
        ])

    def test_load_matches_titles_and_reads_spaced_field_labels(self):
        entries = vault_secrets.parse_mapping(
            "CRETE_BANK_VERIFIER_TOKEN title=Crete Config#bank-verifier\n"
            "DREAMHOST_KEY title=Dreamhost Deploys#private key\n"
        )
        values = vault_secrets.load(entries, self.env, lambda _v: None, self.base)
        self.assertEqual(values["CRETE_BANK_VERIFIER_TOKEN"], BANK)
        self.assertEqual(values["DREAMHOST_KEY"], SSH)
        self.assertTrue(MockVault.saw_cf and MockVault.saw_token)

    def test_github_env_export_masks_and_keeps_newlines(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "env"
            env_file.write_text("")
            env = {**self.env, "GITHUB_ENV": str(env_file),
                   "VAULT_SECRETS": "DREAMHOST_KEY title=Dreamhost Deploys#private key\n"}
            out = tempfile.SpooledTemporaryFile(mode="w+")
            err = tempfile.SpooledTemporaryFile(mode="w+")
            code = vault_secrets.run(env, out, err, [], self.base)
            self.assertEqual(code, 0, err.getvalue() if hasattr(err, "getvalue") else "")
            written = env_file.read_text()
            self.assertIn("DREAMHOST_KEY<<", written)
            self.assertIn("BEGIN OPENSSH PRIVATE KEY", written)
            out.seek(0)
            logged = out.read()
            self.assertIn("::add-mask::", logged)
            self.assertNotIn(BANK, logged)

    def test_print_mode_writes_only_the_field(self):
        out = tempfile.SpooledTemporaryFile(mode="w+")
        err = tempfile.SpooledTemporaryFile(mode="w+")
        code = vault_secrets.run(self.env, out, err, ["--title", "Crete Config", "--field", "bank-verifier"], self.base)
        self.assertEqual(code, 0)
        out.seek(0)
        self.assertEqual(out.read(), BANK + "\n")

    def test_errors_never_quote_secret_values(self):
        env = {**self.env, "VAULT_ROLE_ID": "wrong"}
        out = tempfile.SpooledTemporaryFile(mode="w+")
        err = tempfile.SpooledTemporaryFile(mode="w+")
        code = vault_secrets.run(env, out, err, ["--title", "Crete Config", "--field", "bank-verifier"], self.base)
        self.assertEqual(code, 1)
        err.seek(0)
        text = err.read()
        self.assertNotIn(BANK, text)
        self.assertNotIn(SECRET, text)
        self.assertIn("Vault login failed", text)

    def test_missing_required_field_fails(self):
        entries = vault_secrets.parse_mapping("SIUE_USER title=SIUE#no-such-field\n")
        with self.assertRaises(vault_secrets.LoadError) as e:
            vault_secrets.load(entries, self.env, lambda _v: None, self.base)
        self.assertIn("SIUE_USER", str(e.exception))
        self.assertNotIn("login-password-for-test", str(e.exception))

    def test_optional_missing_item_is_empty(self):
        entries = vault_secrets.parse_mapping("STUDIO_CONFIG title=No Such Item#studio-config optional\n")
        values = vault_secrets.load(entries, self.env, lambda _v: None, self.base)
        self.assertEqual(values["STUDIO_CONFIG"], "")


if __name__ == "__main__":
    unittest.main()
