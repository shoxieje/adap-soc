"""HKDF-SHA256 subkey derivation for storage encryption and keyed hashes."""

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

_SALT = b"agentic-ekyc-storage-v1"


def derive_key(secret: str, label: str) -> bytes:
    """Derive a domain-separated 256-bit key from `secret` using HKDF-SHA256."""
    if not secret:
        raise ValueError("key is empty")
    return HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_SALT,
        info=label.encode("utf-8"),
    ).derive(secret.encode("utf-8"))
