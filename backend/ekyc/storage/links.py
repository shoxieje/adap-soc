"""Short-lived HMAC-signed tokens for staff reads of encrypted store images."""

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass

from ekyc.storage._kdf import derive_key

LINK_TTL_SECONDS = 60
_KEY_LABEL = "image-link"


class InvalidLinkError(ValueError):
    """A malformed, tampered, wrong-key or expired image-link token."""


@dataclass(frozen=True)
class ImageLinkClaims:
    ref: str
    sub: str
    exp: int


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    try:
        raw = text.encode("ascii")
        decoded = base64.urlsafe_b64decode(raw + b"=" * (-len(raw) % 4))
    except UnicodeEncodeError, ValueError:
        raise InvalidLinkError("invalid link token") from None
    if _b64encode(decoded) != text:
        raise InvalidLinkError("invalid link token")
    return decoded


def _mac(key: str, payload_b64: str) -> bytes:
    mac_key = derive_key(key, _KEY_LABEL)
    try:
        msg = payload_b64.encode("ascii")
    except UnicodeEncodeError:
        raise InvalidLinkError("invalid link token") from None
    return hmac.new(mac_key, msg, hashlib.sha256).digest()


def sign_image_token(
    *, key: str, ref: str, sub: str, exp: int | None = None, now: int | None = None
) -> str:
    """Mint `base64url(payload).base64url(HMAC-SHA256)` for one store reference."""
    if not ref or not sub:
        raise ValueError("ref and sub must be non-empty")
    if exp is None:
        exp = (int(time.time()) if now is None else now) + LINK_TTL_SECONDS
    payload = json.dumps(
        {"ref": ref, "sub": sub, "exp": exp}, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    payload_b64 = _b64encode(payload)
    return f"{payload_b64}.{_b64encode(_mac(key, payload_b64))}"


def verify_image_token(
    token: str, *, key: str, now: float | None = None
) -> ImageLinkClaims:
    """Verify signature, payload shape and expiry; raise `InvalidLinkError` on any failure."""
    parts = token.split(".")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise InvalidLinkError("invalid link token")
    payload_b64, sig_b64 = parts
    if not hmac.compare_digest(_b64decode(sig_b64), _mac(key, payload_b64)):
        raise InvalidLinkError("invalid link token")
    try:
        data = json.loads(_b64decode(payload_b64).decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError:
        raise InvalidLinkError("invalid link token") from None
    if not isinstance(data, dict) or set(data) != {"ref", "sub", "exp"}:
        raise InvalidLinkError("invalid link token")
    ref, sub, exp = data["ref"], data["sub"], data["exp"]
    if (
        not isinstance(ref, str)
        or not ref
        or not isinstance(sub, str)
        or not sub
        or not isinstance(exp, int)
        or isinstance(exp, bool)
    ):
        raise InvalidLinkError("invalid link token")
    if (time.time() if now is None else now) >= exp:
        raise InvalidLinkError("invalid link token")
    return ImageLinkClaims(ref=ref, sub=sub, exp=exp)
