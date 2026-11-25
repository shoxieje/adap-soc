"""Passive anti-spoofing on one face (architecture §4, #6).

Both models read a crop of 2.7 times the face box (Silent-Face's geometry):

- `Live1` (served): LIVE-1, an EfficientNet-B0 fine-tuned on CelebA-Spoof
  (`train_spoof.py`); 224 x 224 RGB, ImageNet mean and std; its ONNX output is already
  softmaxed and temperature-scaled, [spoof, live].
- `MiniFASNet` (the earlier model, kept as the L1 baseline): Silent-Face MiniFASNetV2; 80 x 80
  BGR, raw 0-255 values; three outputs print, real, replay.
"""

from typing import Protocol

import numpy as np
import onnxruntime as ort
from PIL import Image

from ekyc.checks.person.faces import Face, onnx_session
from ekyc.checks.pinned import PinnedModel
from ekyc.timing import Timer

CROP_SCALE = 2.7
INPUT_SIZE = 80  # MiniFASNet
REAL = 1  # output index, in both models
LIVE1_SIZE = 224
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)  # ImageNet, as in train_spoof
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


class SpoofModel(Protocol):
    @property
    def version(self) -> str: ...

    def p_real(self, img: Image.Image, face: Face, t: Timer) -> float:
        """Probability in [0, 1] that `face` is a live person, not a print or a screen."""
        ...


def spoof_crop(
    img: Image.Image, face: Face, scale: float = CROP_SCALE, size: int = INPUT_SIZE
) -> Image.Image:
    """The face box grown `scale` times around its centre, kept inside the image (Silent-Face)."""
    x1, y1, x2, y2 = face.box
    bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)
    s = min((img.height - 1) / bh, (img.width - 1) / bw, scale)
    w, h = bw * s, bh * s
    # shifted, not clipped, at the image edge, so the crop keeps its shape (Silent-Face)
    left = min(max(0.0, x1 + bw / 2 - w / 2), img.width - 1 - w)
    top = min(max(0.0, y1 + bh / 2 - h / 2), img.height - 1 - h)
    return img.crop((int(left), int(top), int(left + w) + 1, int(top + h) + 1)).resize(
        (size, size), Image.Resampling.BILINEAR
    )


MINIFASNET = PinnedModel.from_registry("minifasnet", onnx_session)
LIVE1 = PinnedModel.from_registry("LIVE-1", onnx_session)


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


class Live1:
    def __init__(self, model: PinnedModel[ort.InferenceSession] = LIVE1) -> None:
        self._model = model

    @property
    def version(self) -> str:
        return self._model.version

    def p_real(self, img: Image.Image, face: Face, t: Timer) -> float:
        session = self._model.get(t)
        with t.stage("spoof"):
            rgb = np.asarray(spoof_crop(img, face, size=LIVE1_SIZE), dtype=np.float32)
            x = (rgb / 255.0 - MEAN) / STD
            blob = np.ascontiguousarray(x.transpose(2, 0, 1)[None])
            (probs,) = session.run(None, {session.get_inputs()[0].name: blob})
            return float(np.asarray(probs, dtype=np.float64).reshape(-1)[REAL])
