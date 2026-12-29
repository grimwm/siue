"""Read SIUE music keys from HashiCorp Vault. Writes need a token with write access."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Mapping
VAULT_URL = "https://vault-api.happystl.com"
MOUNT = "secret"
PREFIX = "1password/siue"
USER_AGENT = "siue-music/1.0"
TIMEOUT_SECONDS = 30

WRITE_TODO = (
    "TODO: writing music keys needs a HashiCorp Vault token with write access. "
    "The read-only AppRole github-actions-siue-ro cannot create, retitle or archive items. "
    "Set VAULT_TOKEN to a write-capable token after write support exists; until then this command cannot save keys."
)

KEY_TITLE = "SIUE music notes key"
API_TITLE_PREFIX = "SIUE music API key:"


class VaultError(Exception):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


def _request(url: str, headers: Mapping[str, str], body: bytes | None = None) -> tuple[int, Any]:
    request = urllib.request.Request(url, data=body, headers={**headers, "User-Agent": USER_AGENT})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=TIMEOUT_SECONDS) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        error.close()
        return error.code, None
    except (OSError, ValueError) as error:
        raise VaultError(f"could not reach HashiCorp Vault: {type(error).__name__}") from None


class Vault:
    """The same list/fields shape the key tool used with 1Password. Writes raise VaultError."""

    def __init__(self, env: Mapping[str, str] | None = None):
        self.env = dict(env or os.environ)
        self.vault = "SIUE"
        self._token = ""
        self._items: list[dict] | None = None

    def check_version(self) -> None:
        self._login()

    def _headers(self) -> dict[str, str]:
        headers = {"X-Vault-Token": self._token}
        cf_id = self.env.get("CF_ACCESS_CLIENT_ID", "").strip()
        cf_secret = self.env.get("CF_ACCESS_CLIENT_SECRET", "").strip()
        if cf_id:
            headers["CF-Access-Client-Id"] = cf_id
        if cf_secret:
            headers["CF-Access-Client-Secret"] = cf_secret
        return headers

    def _login(self) -> None:
        if self._token:
            return
        token = self.env.get("VAULT_TOKEN", "").strip()
        if token:
            self._token = token
            return
        role = self.env.get("VAULT_ROLE_ID", "").strip()
        secret = self.env.get("VAULT_SECRET_ID", "").strip()
        cf_id = self.env.get("CF_ACCESS_CLIENT_ID", "").strip()
        cf_secret = self.env.get("CF_ACCESS_CLIENT_SECRET", "").strip()
        if not (role and secret and cf_id and cf_secret):
            raise VaultError(
                "HashiCorp Vault is not ready: set VAULT_TOKEN, or VAULT_ROLE_ID, VAULT_SECRET_ID, "
                "CF_ACCESS_CLIENT_ID and CF_ACCESS_CLIENT_SECRET"
            )
        addr = (self.env.get("VAULT_ADDR") or VAULT_URL).rstrip("/")
        status, answer = _request(
            f"{addr}/v1/auth/approle/login",
            {"CF-Access-Client-Id": cf_id, "CF-Access-Client-Secret": cf_secret, "Content-Type": "application/json"},
            json.dumps({"role_id": role, "secret_id": secret}).encode(),
        )
        token = ""
        if isinstance(answer, dict):
            token = str(((answer.get("auth") or {}).get("client_token")) or "")
        if status != 200 or not token:
            raise VaultError(f"Vault AppRole login failed (HTTP {status})")
        self._token = token

    def _get(self, path: str) -> tuple[int, Any]:
        self._login()
        addr = (self.env.get("VAULT_ADDR") or VAULT_URL).rstrip("/")
        return _request(f"{addr}/v1/{path}", self._headers())

    def _load(self) -> list[dict]:
        if self._items is not None:
            return self._items
        status, answer = self._get(f"{MOUNT}/metadata/{PREFIX}?list=true")
        keys: list[str] = []
        if status == 200 and isinstance(answer, dict):
            raw = ((answer.get("data") or {}).get("keys")) or []
            keys = [k.rstrip("/") for k in raw if isinstance(k, str)]
        items: list[dict] = []
        for slug in keys:
            meta_status, meta = self._get(f"{MOUNT}/metadata/{PREFIX}/{slug}")
            title = ""
            if meta_status == 200 and isinstance(meta, dict):
                title = str((((meta.get("data") or {}).get("custom_metadata") or {}).get("title")) or "")
            data_status, data = self._get(f"{MOUNT}/data/{PREFIX}/{slug}")
            fields: dict[str, str] = {}
            if data_status == 200 and isinstance(data, dict):
                raw_fields = ((data.get("data") or {}).get("data")) or {}
                if isinstance(raw_fields, dict):
                    fields = {str(k): v for k, v in raw_fields.items() if isinstance(v, str)}
            if not title:
                title = slug
            tags: list[str] = []
            if title == KEY_TITLE or title.startswith(KEY_TITLE + " "):
                tags.append("siue-music-key")
            if title.startswith(API_TITLE_PREFIX):
                tags.append("siue-music-api")
            items.append({"id": slug, "title": title, "tags": tags, "fields": fields})
        self._items = items
        return items

    def list_items(self, tag: str) -> list[dict]:
        return [{"id": i["id"], "title": i["title"], "tags": i["tags"]} for i in self._load() if tag in i["tags"]]

    def fields(self, item_id: str) -> dict[str, str]:
        for item in self._load():
            if item["id"] == item_id:
                return dict(item["fields"])
        raise VaultError(f"HashiCorp Vault has no SIUE item {item_id}")

    def create(self, title: str, category: str, tags: list[str], fields: list[dict], urls: tuple[str, ...] | list[str] = ()) -> str:
        raise VaultError(WRITE_TODO)

    def retitle(self, item_id: str, title: str) -> None:
        raise VaultError(WRITE_TODO)

    def archive(self, item_id: str) -> None:
        raise VaultError(WRITE_TODO)


class FileVault:
    """Test stand-in: items in a JSON file. Not used unless SIUE_VAULT_STORE is set."""

    def __init__(self, path: str):
        self.vault = "SIUE"
        self.path = path

    def _load(self) -> dict:
        try:
            with open(self.path) as f:
                data = json.load(f)
        except FileNotFoundError:
            return {"items": []}
        return data if isinstance(data, dict) else {"items": []}

    def _save(self, data: dict) -> None:
        with open(self.path, "w") as f:
            json.dump(data, f)

    def check_version(self) -> None:
        return

    def list_items(self, tag: str) -> list[dict]:
        return [{"id": i["id"], "title": i["title"], "tags": i["tags"]}
                for i in self._load().get("items", []) if tag in i.get("tags", [])]

    def fields(self, item_id: str) -> dict[str, str]:
        for item in self._load().get("items", []):
            if item["id"] == item_id:
                return dict(item.get("fields") or {})
        raise VaultError(f"HashiCorp Vault has no SIUE item {item_id}")

    def create(self, title: str, category: str, tags: list[str], fields: list[dict], urls=()) -> str:
        data = self._load()
        item_id = f"item{len(data.get('items', [])) + 1}-{os.urandom(4).hex()}"
        held = {f["label"]: f["value"] for f in fields}
        data.setdefault("items", []).append({"id": item_id, "title": title, "tags": list(tags), "fields": held})
        self._save(data)
        return item_id

    def retitle(self, item_id: str, title: str) -> None:
        data = self._load()
        for item in data.get("items", []):
            if item["id"] == item_id:
                item["title"] = title
        self._save(data)

    def archive(self, item_id: str) -> None:
        data = self._load()
        data["items"] = [i for i in data.get("items", []) if i["id"] != item_id]
        self._save(data)
