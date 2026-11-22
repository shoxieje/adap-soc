"""#4 forgery / recapture: the model input, shared by training and serving (D-038).

The card is straightened to INPUT_SIZE (the ID-1 aspect, rounded to a multiple of 32) at full
resolution, not shrunk to a thumbnail: screen moiré, print dots and edit seams are fine texture.
`straighten` takes the card's four corners (top-left, top-right, bottom-right, bottom-left, in
image pixels); without them the image is taken to be the card already (a flat template, a
dewarped frame). `model_input` gives the float32 CHW array the network reads, ImageNet-normalised.
"""

import numpy as np
import numpy.typing as npt
from PIL import Image

CLASSES = ("genuine", "recapture", "edit")  # the model's outputs, in this order
INPUT_SIZE = (768, 480)  # width, height
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

Quad = tuple[tuple[float, float], ...]


def straighten(img: Image.Image, quad: Quad | None = None) -> Image.Image:
    img = img.convert("RGB")
    if quad is None:
        return img.resize(INPUT_SIZE, Image.Resampling.BICUBIC)
    (tlx, tly), (trx, try_), (brx, bry), (blx, bly) = quad
    # PIL's QUAD maps the output's corners from: upper-left, lower-left, lower-right, upper-right
    return img.transform(
        INPUT_SIZE,
        Image.Transform.QUAD,
        (tlx, tly, blx, bly, brx, bry, trx, try_),
        Image.Resampling.BICUBIC,
    )


def model_input(card: Image.Image) -> npt.NDArray[np.float32]:
    """A straightened card (INPUT_SIZE) -> 3 x H x W float32."""
    if card.size != INPUT_SIZE:
        raise ValueError(
            f"card must be {INPUT_SIZE}, got {card.size}; straighten it first"
        )
    x = np.asarray(card.convert("RGB"), dtype=np.float32) / 255.0
    return ((x - MEAN) / STD).transpose(2, 0, 1).copy()


def attack_score(probs: npt.NDArray[np.floating]) -> float:
    """The check's score: 1 - P(genuine), in [0, 1]."""
    return float(np.clip(1.0 - probs[0], 0.0, 1.0))
