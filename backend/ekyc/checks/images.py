"""Read an image from the encrypted store for a check: upright (EXIF applied) and RGB.

A missing, tampered or undecodable image raises CheckFailure("IMAGE_UNREADABLE").
"""

import io

from PIL import Image, ImageOps, UnidentifiedImageError

from ekyc.checks.base import CheckFailure
from ekyc.storage.store import ImageStore, StoreError


def load_image(store: ImageStore, ref: str) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(store.get(ref)))
        img.load()
    except StoreError, UnidentifiedImageError, OSError:
        raise CheckFailure("IMAGE_UNREADABLE")
    return ImageOps.exif_transpose(img).convert("RGB")
