"""DOC-1 pixels, shared unchanged by server, data validation and Colab training."""

import numpy as np
from PIL import Image

from ekyc.checks.document.card_detect import detect_card
from ekyc.checks.document.forgery_features import MEAN, STD, straighten
from ekyc.checks.document.type_dataset import LABELS

CLASSES = LABELS
INPUT_SIZE = (320, 224)


def prepare_input(image: Image.Image) -> np.ndarray:
    card = straighten(image, detect_card(image).quad).convert("RGB").resize(INPUT_SIZE)
    pixels = np.asarray(card, dtype=np.float32) / 255
    return ((pixels - MEAN) / STD).transpose(2, 0, 1).copy()
