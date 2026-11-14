"""Receiving one side of the card (D-033)."""

from datetime import UTC, datetime

from ekyc.capture.images import check_image
from ekyc.contracts.capture import CardCapture, CardSide
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, new_ref

CARD_MIN_SHORT_SIDE = 480  # pixels; below this nothing on the card is readable


def ingest_card(store: ImageStore, data: bytes, side: CardSide) -> CardCapture:
    """Validate the uploaded frame, store it and its `CardCapture`. Raises `CaptureRejected`."""
    image = check_image(data, min_short_side=CARD_MIN_SHORT_SIDE)
    ref = new_ref("img")
    store.put(ref, image.data)
    capture = CardCapture(
        capture_id=new_capture_id(),
        side=side,
        image=ref,
        mime=image.mime,
        width=image.width,
        height=image.height,
        captured_at=datetime.now(UTC),
    )
    save_capture(store, capture)
    return capture
