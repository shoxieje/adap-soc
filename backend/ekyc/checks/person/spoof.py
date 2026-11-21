"""Passive anti-spoofing on one face: Silent-Face MiniFASNetV2 (architecture §4, #6).

The model reads an 80 x 80 crop of 2.7 times the face box, BGR, raw 0-255 values (Silent-Face's
own preprocessing; a tight face crop, as in the first draft, is not what it was trained on).
Its three outputs are print, real, replay; the probability of "real" is the score.
"""

from typing import Protocol

import numpy as np
import onnxruntime as ort
from PIL import Image

from ekyc.checks.person.faces import Face, onnx_session
from ekyc.checks.pinned import PinnedModel
from ekyc.timing import Timer

CROP_SCALE = 2.7
INPUT_SIZE = 80
REAL = 1  # output index


class SpoofModel(Protocol):
    @property
    def version(self) -> str: ...

    def p_real(self, img: Image.Image, face: Face, t: Timer) -> float:
        """Probability in [0, 1] that `face` is a live person, not a print or a screen."""
        ...


def spoof_crop(img: Image.Image, face: Face, scale: float = CROP_SCALE) -> Image.Image:
    """The face box grown `scale` times around its centre, kept inside the image (Silent-Face)."""
    x1, y1, x2, y2 = face.box
    bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)
    s = min((img.height - 1) / bh, (img.width - 1) / bw, scale)
    w, h = bw * s, bh * s
    # shifted, not clipped, at the image edge, so the crop keeps its shape (Silent-Face)
    left = min(max(0.0, x1 + bw / 2 - w / 2), img.width - 1 - w)
    top = min(max(0.0, y1 + bh / 2 - h / 2), img.height - 1 - h)
    return img.crop((int(left), int(top), int(left + w) + 1, int(top + h) + 1)).resize(
        (INPUT_SIZE, INPUT_SIZE), Image.Resampling.BILINEAR
    )


MINIFASNET = PinnedModel(
    "minifasnet",
    "v2",
    "MiniFASNetV2.onnx",
    "b32929adc2d9c34b9486f8c4c7bc97c1b69bc0ea9befefc380e4faae4e463907",
    onnx_session,
)


class MiniFASNet:
    def __init__(self, model: PinnedModel[ort.InferenceSession] = MINIFASNET) -> None:
        self._model = model

    @property
    def version(self) -> str:
        return self._model.version

    def p_real(self, img: Image.Image, face: Face, t: Timer) -> float:
        session = self._model.get(t)
        with t.stage("spoof"):
            bgr = np.asarray(spoof_crop(img, face), dtype=np.float32)[:, :, ::-1]
            blob = np.ascontiguousarray(bgr.transpose(2, 0, 1)[None])
            (logits,) = session.run(None, {session.get_inputs()[0].name: blob})
            z = np.asarray(logits, dtype=np.float64).reshape(-1)
            p = np.exp(z - z.max())
            return float(p[REAL] / p.sum())
