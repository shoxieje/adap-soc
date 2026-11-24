"""The encrypted image store: AES-256-GCM blobs on a local volume, addressed by reference.

Each blob is `nonce (12 bytes) || ciphertext+tag`, with the reference as associated data, so a
blob copied to another reference fails to decrypt. The key is derived from `IMAGE_STORE_KEY`
using HKDF-SHA256 (`image-store` domain info), so any secret string works; the backend refuses
the "changethis" placeholder outside development (`app/core/config.py`).
"""

import os
import re
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ekyc.storage._kdf import derive_key

_REPO_ROOT = Path(__file__).resolve().parents[3]
_REF = re.compile(r"[a-z]+-[0-9a-f]{32}")


class StoreError(Exception):
    """A missing, unreadable or tampered blob."""


class BlobNotFoundError(StoreError):
    """A blob whose reference is not present in the store (e.g. deleted)."""


def new_ref(kind: str) -> str:
    """A fresh reference, e.g. `img-3f2a…` (128 random bits)."""
    if not kind.isalpha() or not kind.islower():
        raise ValueError("kind must be lowercase letters")
    return f"{kind}-{secrets.token_hex(16)}"


class ImageStore:
    def __init__(self, root: Path, key: str) -> None:
        if not key:
            raise ValueError("IMAGE_STORE_KEY is empty")
        self.root = root
        self._aead = AESGCM(derive_key(key, "image-store"))

    def _path(self, ref: str) -> Path:
        if not _REF.fullmatch(ref):
            raise StoreError(f"not a store reference: {ref!r}")
        return self.root / ref[-2:] / ref

    def put(self, ref: str, data: bytes) -> None:
        path = self._path(ref)
        if path.exists():
            raise StoreError(f"{ref} already exists")
        path.parent.mkdir(parents=True, exist_ok=True)
        nonce = secrets.token_bytes(12)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(nonce + self._aead.encrypt(nonce, data, ref.encode()))
        tmp.replace(path)

    def get(self, ref: str) -> bytes:
        try:
            blob = self._path(ref).read_bytes()
        except FileNotFoundError:
            raise BlobNotFoundError(f"{ref} not found")
        try:
            return self._aead.decrypt(blob[:12], blob[12:], ref.encode())
        except InvalidTag:
            raise StoreError(f"{ref} failed authentication (wrong key or tampered)")

    def delete(self, ref: str) -> None:
        self._path(ref).unlink(missing_ok=True)


def open_store() -> ImageStore:
    """The store from the environment: `IMAGE_STORE_DIR` (default `data/store/` at the repo
    root; `/app/data/store` in the backend container) and `IMAGE_STORE_KEY` (required).

    Outside the app, load the variables from `.env`, e.g. `uv run --env-file ../.env …`.
    """
    key = os.environ.get("IMAGE_STORE_KEY")
    if not key:
        raise StoreError("IMAGE_STORE_KEY is not set")
    return ImageStore(store_root(os.environ.get("IMAGE_STORE_DIR")), key)


def store_root(configured: str | None) -> Path:
    return Path(configured) if configured else _REPO_ROOT / "data" / "store"
