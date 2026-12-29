#!/usr/bin/env python3
"""Load SIUE secrets from HashiCorp Vault.

GitHub Actions (production environment):
    VAULT_SECRETS   one mapping per line:
        NAME secret/data/1password/siue/<slug>#<field>
        NAME secret/data/1password/siue/<slug>#<field> optional
    The four credentials VAULT_ROLE_ID, VAULT_SECRET_ID,
    CF_ACCESS_CLIENT_ID and CF_ACCESS_CLIENT_SECRET must be set.
    Values are masked and written to $GITHUB_ENV.

Print one field (Makefile, a person at a terminal):
    python3 vault_secrets.py --path crete-config --field bank-verifier
    The value goes to stdout. Nothing else is printed on success.

The AppRole github-actions-siue-ro can read the seven SIUE paths and
their metadata. It cannot list secret/metadata/1password/siue/, so this
loader never lists. Auth is a Vault AppRole login through Cloudflare
Access, or VAULT_TOKEN when that is already set. VAULT_ADDR defaults to
https://vault-api.happystl.com. Every request sends the Cloudflare
Access headers. Secret values, the Vault token, and the AppRole
credentials are never printed. Errors name a path, a field or an HTTP
status, never a value or a response body.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from http.client import HTTPException
from typing import Any, NamedTuple, TextIO

VAULT_URL = "https://vault-api.happystl.com"
MOUNT = "secret"
VAULT_PREFIX = "1password/siue"
USER_AGENT = "siue-deploy/1.0"
TIMEOUT_SECONDS = 30
GITHUB_SECRETS: tuple[str, ...] = (
    "CF_ACCESS_CLIENT_ID",
    "CF_ACCESS_CLIENT_SECRET",
    "VAULT_ROLE_ID",
    "VAULT_SECRET_ID",
)

# Exact KV v2 slugs the read-only AppRole may read. No list permission.
SIUE_PATHS: dict[str, str] = {
    "siue": "SIUE",
    "siue-music-studio-config": "SIUE music studio config",
    "dreamhost-deploys": "Dreamhost Deploys",
    "crete-config": "Crete Config",
    "siue-music-api-key-publish": "SIUE music API key: publish",
    "siue-music-api-key-pickup": "SIUE music API key: pickup",
    "siue-music-notes-key": "SIUE music notes key",
}

_NAME_RE = re.compile(r"[A-Z_][A-Z0-9_]*")
_PATH_RE = re.compile(r"(secret/data/1password/siue/([A-Za-z0-9][A-Za-z0-9._-]*))#(.+)$")
_SLUG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class LoadError(Exception):
    """A failure whose message is safe to print."""


class Entry(NamedTuple):
    name: str
    path: str
    slug: str
    field: str
    optional: bool


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Cloudflare Access redirects a rejected token to a login page."""

    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


def field_candidates(label: str) -> list[str]:
    """The 1Password label, then the hyphen and underscore forms other copies use."""
    seen: list[str] = []
    for name in (label, label.replace(" ", "-"), label.replace(" ", "_"), label.replace("-", "_")):
        if name and name not in seen:
            seen.append(name)
    return seen


def parse_mapping(text: str) -> list[Entry]:
    entries: list[Entry] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        optional = False
        if line.endswith(" optional"):
            optional = True
            line = line[: -len(" optional")].rstrip()
        parts = line.split(None, 1)
        if len(parts) != 2 or _NAME_RE.fullmatch(parts[0]) is None:
            raise LoadError(
                f"VAULT_SECRETS has a line that is not 'NAME secret/data/1password/siue/<slug>#<field> [optional]': {raw.strip()}"
            )
        matched = _PATH_RE.fullmatch(parts[1])
        if matched is None:
            raise LoadError(
                f"VAULT_SECRETS has a line that is not 'NAME secret/data/1password/siue/<slug>#<field> [optional]': {raw.strip()}"
            )
        path, slug, field = matched.group(1), matched.group(2), matched.group(3).strip()
        if slug not in SIUE_PATHS:
            raise LoadError(f"VAULT_SECRETS names a path the SIUE AppRole cannot read: {slug}")
        if not field:
            raise LoadError(f"VAULT_SECRETS has an empty field: {raw.strip()}")
        if any(entry.name == parts[0] for entry in entries):
            raise LoadError(f"VAULT_SECRETS names {parts[0]} twice")
        entries.append(Entry(parts[0], path, slug, field, optional))
    if not entries:
        raise LoadError("VAULT_SECRETS names no variables")
    return entries


def escape_mask(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def mask_lines(value: str) -> list[str]:
    if value.strip() == "":
        return []
    masks = [value]
    lines = re.split(r"\r\n|\r|\n", value)
    if len(lines) > 1:
        masks += [line for line in lines if len(line.strip()) >= 8 and not line.startswith("-----")]
    return [f"::add-mask::{escape_mask(mask)}\n" for mask in masks]


def env_file_entry(name: str, value: str, new_token: Callable[[], str] = lambda: secrets.token_hex(16)) -> str:
    delimiter = f"vault_{new_token()}"
    while delimiter in value:
        delimiter = f"vault_{new_token()}"
    return f"{name}<<{delimiter}\n{value}\n{delimiter}\n"


def _request(url: str, headers: Mapping[str, str], what: str, body: bytes | None = None) -> tuple[int, Any]:
    request = urllib.request.Request(url, data=body, headers={**headers, "User-Agent": USER_AGENT})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT_SECONDS) as response:
            payload = response.read()
            status = response.status
    except urllib.error.HTTPError as error:
        error.close()
        if 300 <= error.code < 400:
            raise LoadError(
                f"{what}: HTTP {error.code} redirect, not followed. "
                "Cloudflare Access may have rejected the service token."
            ) from None
        return error.code, None
    except (OSError, HTTPException):
        raise LoadError(f"{what}: could not reach Vault") from None
    try:
        return status, json.loads(payload)
    except ValueError:
        raise LoadError(f"{what}: the answer is not valid JSON") from None


def _dig(value: Any, *keys: str) -> Any:
    for key in keys:
        value = value.get(key) if isinstance(value, dict) else None
    return value


def _text(value: Any) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, str) and value.strip() != "":
        return value
    return ""


class Vault:
    def __init__(self, login: Mapping[str, str], base_url: str):
        self.base_url = base_url.rstrip("/")
        self.access = {
            "CF-Access-Client-Id": login.get("CF_ACCESS_CLIENT_ID", ""),
            "CF-Access-Client-Secret": login.get("CF_ACCESS_CLIENT_SECRET", ""),
        }
        token = login.get("VAULT_TOKEN", "").strip()
        if token:
            self.token = token
        else:
            self.token = self._approle(login)
        self._data: dict[str, dict[str, str]] = {}

    def _headers(self) -> dict[str, str]:
        headers = {k: v for k, v in self.access.items() if v}
        headers["X-Vault-Token"] = self.token
        return headers

    def _approle(self, login: Mapping[str, str]) -> str:
        missing = [name for name in GITHUB_SECRETS if not login.get(name, "").strip()]
        if missing:
            raise LoadError(f"Missing Vault credential(s): {' '.join(missing)}")
        status, answer = _request(
            f"{self.base_url}/v1/auth/approle/login",
            {**{k: v for k, v in self.access.items() if v}, "Content-Type": "application/json"},
            "Vault login failed",
            json.dumps({"role_id": login["VAULT_ROLE_ID"], "secret_id": login["VAULT_SECRET_ID"]}).encode(),
        )
        if status != 200:
            raise LoadError(f"Vault login failed: HTTP {status}")
        token = _text(_dig(answer, "auth", "client_token"))
        if token == "":
            raise LoadError("Vault login failed: no client token in the answer")
        return token

    def _get(self, path: str, what: str) -> tuple[int, Any]:
        return _request(f"{self.base_url}/v1/{path}", self._headers(), what)

    def data(self, slug: str) -> dict[str, str]:
        if slug not in SIUE_PATHS:
            raise LoadError(f"No SIUE Vault path {slug}")
        if slug in self._data:
            return self._data[slug]
        status, answer = self._get(f"{MOUNT}/data/{VAULT_PREFIX}/{slug}", f"Could not read {slug}")
        if status != 200:
            raise LoadError(f"Could not read {slug}: HTTP {status}")
        raw = _dig(answer, "data", "data")
        if not isinstance(raw, dict):
            raise LoadError(f"Could not read {slug}: the answer holds no values")
        item = {str(k): v for k, v in raw.items() if isinstance(v, str)}
        self._data[slug] = item
        return item

    def field(self, slug: str, label: str) -> str:
        item = self.data(slug)
        for name in field_candidates(label):
            value = _text(item.get(name))
            if value:
                return value
        return ""


def load(entries: list[Entry], login: Mapping[str, str], mask: Callable[[str], None], base_url: str) -> dict[str, str]:
    vault = Vault(login, base_url)
    mask(vault.token)
    values: dict[str, str] = {}
    for entry in entries:
        try:
            values[entry.name] = vault.field(entry.slug, entry.field)
        except LoadError:
            if entry.optional:
                values[entry.name] = ""
                continue
            raise
        mask(values[entry.name])
        if not entry.optional and values[entry.name] == "":
            raise LoadError(f"Missing required value {entry.name} ({entry.slug} / {entry.field})")
    return values


def login_from(env: Mapping[str, str]) -> dict[str, str]:
    names = (*GITHUB_SECRETS, "VAULT_TOKEN")
    return {name: env.get(name, "").strip() for name in names}


def run(env: Mapping[str, str], stdout: TextIO, stderr: TextIO, argv: list[str], base_url: str | None = None) -> int:
    addr = (base_url or env.get("VAULT_ADDR") or VAULT_URL).rstrip("/")

    def mask(value: str) -> None:
        if env.get("GITHUB_ACTIONS") == "true":
            stdout.writelines(mask_lines(value))
            stdout.flush()

    try:
        if argv[:1] == ["--path"] or (len(argv) >= 4 and argv[0] == "--path"):
            if len(argv) != 4 or argv[0] != "--path" or argv[2] != "--field":
                raise LoadError("usage: vault_secrets.py --path SLUG --field FIELD")
            slug = argv[1]
            if slug.startswith("secret/data/1password/siue/"):
                slug = slug.rsplit("/", 1)[-1]
            if not _SLUG_RE.fullmatch(slug):
                raise LoadError("usage: vault_secrets.py --path SLUG --field FIELD")
            vault = Vault(login_from(env), addr)
            value = vault.field(slug, argv[3])
            if value == "":
                raise LoadError(f"Vault holds no {argv[3]} for {slug}")
            stdout.write(value)
            if not value.endswith("\n"):
                stdout.write("\n")
            return 0

        if env.get("GITHUB_ACTIONS") != "true" or not env.get("GITHUB_ENV"):
            print("Refusing to load secrets outside GitHub Actions.", file=stderr)
            return 2
        entries = parse_mapping(env.get("VAULT_SECRETS", ""))
        values = load(entries, login_from(env), mask, addr)
        exported = "".join(env_file_entry(name, value) for name, value in values.items()).encode()
        with open(env["GITHUB_ENV"], "ab") as env_file:
            env_file.write(exported)
    except LoadError as error:
        print(error, file=stderr)
        return 1
    except Exception as error:  # noqa: BLE001 - the message or traceback could quote a value
        print(f"Loading secrets failed: {type(error).__name__}", file=stderr)
        return 1

    for name, value in values.items():
        print(f"{name} {'loaded' if value else 'is not set in Vault (optional), exported empty'}", file=stdout)
    return 0


if __name__ == "__main__":
    sys.exit(run(os.environ, sys.stdout, sys.stderr, sys.argv[1:]))
