"""CardCapture: one side of the CCCD as the applicant's camera took it (D-033).

The Lead's slice receives the image, validates it and writes one of these to the image store;
M1's document checks (#1-#4) read it. A check receives it through
`CheckInput.refs["card_front"]` or `CheckInput.refs["card_back"]` (the `capture_id`) and loads
it with `ekyc.storage.captures.load_card()`.

The image is the full camera frame, uncropped, exactly as uploaded: #1 finds the card itself,
and #4 uses what is around the card (a screen bezel, moiré past the edge).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CardSide = Literal["front", "back"]
ImageMime = Literal["image/jpeg", "image/png"]


class CardCapture(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    capture_id: str
    side: CardSide
    image: str  # image-store reference, never raw bytes
    mime: ImageMime
    width: int = Field(gt=0)  # pixels, after the EXIF orientation is applied
    height: int = Field(gt=0)
    captured_at: datetime
