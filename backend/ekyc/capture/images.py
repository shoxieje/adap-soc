"""Validating an uploaded image (a card side or the selfie still)."""

import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from ekyc.capture.rejection import CaptureRejected
from ekyc.contracts.capture import ImageMime

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 4096 * 4096
_MIME: dict[str, ImageMime] = {"JPEG": "image/jpeg", "PNG": "image/png"}


@dataclass(frozen=True)
class CheckedImage:
    data: bytes  # what is stored
    mime: ImageMime
    width: int
    height: int


def check_image(data: bytes, *, min_short_side: int) -> CheckedImage:
    """A JPEG or PNG within the size limits, upright.

    The bytes are stored unchanged when the image carries no EXIF (a canvas capture never
    does), so #4 sees exactly what the camera gave. An image with EXIF (a dev-build file) is
    turned upright and re-encoded without its metadata, so no location or device data is kept.
    """
    if len(data) > MAX_IMAGE_BYTES:
        raise CaptureRejected("IMAGE_TOO_LARGE", f"{len(data)} bytes")
    try:
        img: Image.Image = Image.open(io.BytesIO(data))
    except UnidentifiedImageError:
        raise CaptureRejected("IMAGE_FORMAT", "not an image")
    fmt = img.format or ""
    mime = _MIME.get(fmt)
    if mime is None:
        raise CaptureRejected("IMAGE_FORMAT", f"{fmt} is not JPEG or PNG")
    if img.width * img.height > MAX_IMAGE_PIXELS:
        raise CaptureRejected("IMAGE_TOO_LARGE", f"{img.width}x{img.height}")
    try:
        img.load()
    except OSError as e:
        raise CaptureRejected("IMAGE_FORMAT", f"cannot decode: {e}")

    if img.getexif():
        img = ImageOps.exif_transpose(img)
        out = io.BytesIO()
        if mime == "image/jpeg":
            img.convert("RGB").save(out, "JPEG", quality=95)
        else:
            img.save(out, "PNG")
        data = out.getvalue()

    if min(img.width, img.height) < min_short_side:
        raise CaptureRejected("IMAGE_TOO_SMALL", f"{img.width}x{img.height}")
    return CheckedImage(data=data, mime=mime, width=img.width, height=img.height)
