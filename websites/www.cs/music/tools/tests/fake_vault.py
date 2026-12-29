"""A writable stand-in for HashiCorp Vault in tests. Items live in $FAKE_VAULT_STORE."""
import json
import os

from siue_music.vault import API_TITLE_PREFIX, KEY_TITLE, VaultError

WRITE_TODO = (
    "TODO: writing music keys needs a HashiCorp Vault token with write access. "
    "The read-only AppRole github-actions-siue-ro cannot create, retitle or archive items."
)


class FakeVault:
    def __init__(self, store: dict | None = None):
        self.vault = "SIUE"
        self.store = store if store is not None else {"items": []}

    def check_version(self) -> None:
        return

    def list_items(self, tag: str) -> list[dict]:
        return [{"id": i["id"], "title": i["title"], "tags": i["tags"]}
                for i in self.store["items"] if tag in i["tags"]]

    def fields(self, item_id: str) -> dict[str, str]:
        for item in self.store["items"]:
            if item["id"] == item_id:
                return dict(item["fields"])
        raise VaultError(f"HashiCorp Vault has no SIUE item {item_id}")

    def create(self, title: str, category: str, tags: list[str], fields: list[dict], urls=()) -> str:
        item_id = f"item{os.urandom(8).hex()}"
        held = {f["label"]: f["value"] for f in fields}
        self.store["items"].append({"id": item_id, "title": title, "tags": list(tags), "fields": held, "urls": list(urls)})
        path = os.environ.get("SIUE_VAULT_STORE")
        if path:
            with open(path, "w") as f:
                json.dump(self.store, f)
        return item_id

    def retitle(self, item_id: str, title: str) -> None:
        for item in self.store["items"]:
            if item["id"] == item_id:
                item["title"] = title
                path = os.environ.get("SIUE_VAULT_STORE")
                if path:
                    with open(path, "w") as f:
                        json.dump(self.store, f)
                return
        raise VaultError(f"HashiCorp Vault has no SIUE item {item_id}")

    def archive(self, item_id: str) -> None:
        self.store["items"] = [i for i in self.store["items"] if i["id"] != item_id]
        path = os.environ.get("SIUE_VAULT_STORE")
        if path:
            with open(path, "w") as f:
                json.dump(self.store, f)


def tags_for(title: str) -> list[str]:
    tags: list[str] = []
    if title == KEY_TITLE or title.startswith(KEY_TITLE + " "):
        tags.append("siue-music-key")
    if title.startswith(API_TITLE_PREFIX):
        tags.append("siue-music-api")
    return tags
