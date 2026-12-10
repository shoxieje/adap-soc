"""Signed short-lived image reads for staff (`<img src>` cannot carry a bearer token)."""

from fastapi import APIRouter, HTTPException, Response

from app.api.routes.captures import StoreDep
from app.core.config import settings
from ekyc.storage.links import InvalidLinkError, verify_image_token
from ekyc.storage.store import BlobNotFoundError

router = APIRouter(prefix="/images", tags=["images"])

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"


def detect_image_media_type(data: bytes) -> str:
    """Detect image MIME type from magic bytes; never mis-label PNG as JPEG under nosniff."""
    if data.startswith(_PNG_MAGIC):
        return "image/png"
    if data.startswith(_JPEG_MAGIC):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


@router.get("/{token}")
def read_image(token: str, store: StoreDep) -> Response:
    """Serve one decrypted image authorized solely by its 60 s HMAC token."""
    try:
        claims = verify_image_token(token, key=settings.IMAGE_STORE_KEY)
    except InvalidLinkError:
        raise HTTPException(status_code=404, detail={"code": "LINK_INVALID"})
    try:
        data = store.get(claims.ref)
    except BlobNotFoundError:
        raise HTTPException(status_code=410, detail={"code": "IMAGE_GONE"})
    return Response(
        content=data,
        media_type=detect_image_media_type(data),
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        },
    )
