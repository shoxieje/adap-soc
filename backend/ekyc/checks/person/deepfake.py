"""#7 deepfake / synthetic face, **report-only** (policy R2b: a high score adds a confidence
warning, AMBER, never RED on its own).

Model: CommunityForensics ViT-S (Park & Owens, CVPR 2025; MIT), a detector of AI-generated
images trained on 4,803 generators, as published in ONNX. It reads the whole picture the way it
was trained (shortest edge 440, bicubic; centre crop 384; CLIP normalisation) and gives one
logit; sigmoid = probability the image is generated.

The check scores the still and up to `FRAMES` frames spread over the clip; the score is their
median, so one odd frame neither raises nor hides a warning. Higher is riskier. The eval set is
D-016 (L1 reports AUC only).
"""

from collections.abc import Callable

import numpy as np
import onnxruntime as ort
from PIL import Image

from ekyc.checks.base import CheckFailure, Score, ScoredCheck
from ekyc.checks.images import load_image
from ekyc.checks.person.faces import onnx_session
from ekyc.checks.person.liveness import pick_frames
from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.check import CheckInput
from ekyc.storage.captures import load_liveness
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer

FRAMES = 8
SHORT_EDGE, CROP = 440, 384
CLIP_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
CLIP_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)

COMMUNITY_FORENSICS = PinnedModel(
    "communityforensics",
    "vit-s-384",
    "model.onnx",
    "a42c7d740fbb345ba9a26d469b22f301d73089ce3c6da993877ed2b6965a8ba1",
    onnx_session,
)


def preprocess(img: Image.Image) -> np.ndarray:
    scale = SHORT_EDGE / min(img.size)
    w, h = round(img.width * scale), round(img.height * scale)
    img = img.resize((w, h), Image.Resampling.BICUBIC)
    left, top = (w - CROP) // 2, (h - CROP) // 2
    arr = np.asarray(img.crop((left, top, left + CROP, top + CROP)), dtype=np.float32)
    return (((arr / 255.0) - CLIP_MEAN) / CLIP_STD).transpose(2, 0, 1)[None]


class Deepfake(ScoredCheck):
    name = "deepfake"
    number = 7

    def __init__(
        self,
        model: PinnedModel[ort.InferenceSession] = COMMUNITY_FORENSICS,
        store: Callable[[], ImageStore] = open_store,
    ) -> None:
        self._model = model
        self._store = store
        self.model_version = model.version

    def p_fake(self, img: Image.Image, t: Timer) -> float:
        session = self._model.get(t)
        with t.stage("infer"):
            (logit,) = session.run(None, {"pixel_values": preprocess(img)})
            return float(1.0 / (1.0 + np.exp(-float(np.asarray(logit).reshape(-1)[0]))))

    def _score(self, inp: CheckInput, t: Timer) -> Score:
        clip_id = inp.refs.get("liveness_capture")
        if clip_id is None:
            raise CheckFailure("MISSING_INPUT")
        with t.stage("load"):
            try:
                store = self._store()
                cap = load_liveness(store, clip_id)
            except StoreError, ValueError:
                raise CheckFailure("IMAGE_UNREADABLE")
            refs = [
                cap.still,
                *(cap.frames[i].image for i in pick_frames(len(cap.frames), FRAMES)),
            ]
            images = [load_image(store, r) for r in refs]
        probs = [self.p_fake(img, t) for img in images]
        return Score(
            value=float(np.median(probs)),
            evidence={
                "liveness_capture": clip_id,
                "images_scored": len(probs),
                "p_fake_max": round(max(probs), 4),
            },
        )
