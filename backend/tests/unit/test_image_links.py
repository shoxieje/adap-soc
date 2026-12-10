"""Short-lived signed image links (`ekyc.storage.links`) and `/api/v1/images/{token}`."""

import base64
import hashlib
import hmac
import json
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.main import api_router
from app.api.routes.captures import get_store
from app.core.config import settings
from ekyc.storage._kdf import derive_key
from ekyc.storage.links import (
    LINK_TTL_SECONDS,
    InvalidLinkError,
    sign_image_token,
    verify_image_token,
)
from ekyc.storage.store import ImageStore, new_ref

KEY = "test-image-store-key"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def test_token_round_trip_and_shape() -> None:
    assert LINK_TTL_SECONDS == 60
    ref = new_ref("img")
    token = sign_image_token(key=KEY, ref=ref, sub="reviewer-1", now=1_700_000_000)
    payload_b64, sig_b64 = token.split(".")
    assert payload_b64 and sig_b64
    raw = payload_b64 + "=" * (-len(payload_b64) % 4)
    assert json.loads(base64.urlsafe_b64decode(raw)) == {
        "ref": ref,
        "sub": "reviewer-1",
        "exp": 1_700_000_060,
    }
    claims = verify_image_token(token, key=KEY, now=1_700_000_059)
    assert (claims.ref, claims.sub, claims.exp) == (ref, "reviewer-1", 1_700_000_060)


def test_tampered_payload_signature_wrong_key_and_expiry_are_rejected() -> None:
    ref_a, ref_b = new_ref("img"), new_ref("img")
    token = sign_image_token(key=KEY, ref=ref_a, sub="reviewer-1", now=1_000)
    payload_b64, sig_b64 = token.split(".")
    forged = _b64(
        json.dumps({"ref": ref_b, "sub": "reviewer-1", "exp": 1_060}).encode()
    )
    flipped = ("A" if sig_b64[0] != "A" else "B") + sig_b64[1:]

    for bad in (
        f"{forged}.{sig_b64}",
        f"{payload_b64}.{flipped}",
        "",
        "nodot",
        "a.b.c",
        "!!!.!!!",
    ):
        with pytest.raises(InvalidLinkError):
            verify_image_token(bad, key=KEY, now=1_001)
    with pytest.raises(InvalidLinkError):
        verify_image_token(token, key="another-key", now=1_001)
    for now in (1_060, 1_061):
        with pytest.raises(InvalidLinkError):
            verify_image_token(token, key=KEY, now=now)
    for wrong_key in (KEY.encode(), derive_key(KEY, "image-store")):
        bad_sig = _b64(
            hmac.new(wrong_key, payload_b64.encode(), hashlib.sha256).digest()
        )
        with pytest.raises(InvalidLinkError):
            verify_image_token(f"{payload_b64}.{bad_sig}", key=KEY, now=1_001)


def test_token_for_ref_a_cannot_fetch_ref_b(tmp_path: Path) -> None:
    store = ImageStore(tmp_path / "store", KEY)
    ref_a, ref_b = new_ref("img"), new_ref("img")
    store.put(ref_a, b"bytes-for-a")
    store.put(ref_b, b"bytes-for-b")
    token_a = sign_image_token(key=KEY, ref=ref_a, sub="reviewer-1", now=1_000)
    token_b = sign_image_token(key=KEY, ref=ref_b, sub="reviewer-1", now=1_000)

    claims = verify_image_token(token_a, key=KEY, now=1_001)
    assert claims.ref == ref_a and store.get(claims.ref) == b"bytes-for-a"
    with pytest.raises(InvalidLinkError):
        verify_image_token(
            f"{token_b.split('.')[0]}.{token_a.split('.')[1]}", key=KEY, now=1_001
        )


def test_images_route_serves_decrypted_bytes_and_enforces_token_and_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "IMAGE_STORE_KEY", KEY)
    store = ImageStore(tmp_path / "store", KEY)
    ref_a, ref_b = new_ref("img"), new_ref("img")
    jpeg_a, jpeg_b = b"\xff\xd8\xff\xe0jpeg-a", b"\xff\xd8\xff\xe0jpeg-b"
    store.put(ref_a, jpeg_a)
    store.put(ref_b, jpeg_b)

    app = FastAPI()
    app.include_router(api_router, prefix=settings.API_V1_STR)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    token_a = sign_image_token(key=KEY, ref=ref_a, sub="reviewer-1")
    r = client.get(f"{settings.API_V1_STR}/images/{token_a}")
    assert r.status_code == 200 and r.content == jpeg_a
    assert r.headers["content-type"] == "image/jpeg"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["x-content-type-options"] == "nosniff"

    expired = sign_image_token(
        key=KEY, ref=ref_a, sub="reviewer-1", exp=int(time.time()) - 1
    )
    bad_sig = token_a[:-1] + ("A" if token_a[-1] != "A" else "B")
    for bad in ("malformed", bad_sig, expired):
        resp = client.get(f"{settings.API_V1_STR}/images/{bad}")
        assert resp.status_code == 404
        assert resp.json()["detail"] == {"code": "LINK_INVALID"}

    store.delete(ref_a)
    gone = client.get(f"{settings.API_V1_STR}/images/{token_a}")
    assert gone.status_code == 410 and gone.json()["detail"] == {"code": "IMAGE_GONE"}


def test_images_route_detects_png_jpeg_and_unknown_media_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "IMAGE_STORE_KEY", KEY)
    store = ImageStore(tmp_path / "store", KEY)

    samples = [
        (b"\x89PNG\r\n\x1a\nfake-png-payload", "image/png"),
        (b"\xff\xd8\xff\xe0fake-jpeg-payload", "image/jpeg"),
        (b"RIFF\x00\x00\x00\x00WEBPfake-webp", "image/webp"),
        (b"not-a-known-image-header", "application/octet-stream"),
    ]

    app = FastAPI()
    app.include_router(api_router, prefix=settings.API_V1_STR)
    app.dependency_overrides[get_store] = lambda: store
    client = TestClient(app)

    for payload, expected_mime in samples:
        ref = new_ref("img")
        store.put(ref, payload)
        token = sign_image_token(key=KEY, ref=ref, sub="reviewer-1")
        r = client.get(f"{settings.API_V1_STR}/images/{token}")
        assert r.status_code == 200
        assert r.content == payload
        assert r.headers["content-type"] == expected_mime
        assert r.headers["x-content-type-options"] == "nosniff"
