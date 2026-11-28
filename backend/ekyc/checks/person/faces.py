"""Faces for the person checks: detect, align, embed, and read the head pose from the landmarks.

The models are InsightFace `buffalo_l` (architecture §4): SCRFD `det_10g` finds faces and their
five landmarks, ArcFace `w600k_r50` embeds a face aligned on those landmarks. Both run on
onnxruntime (or on Triton, `ekyc.checks.triton`), pinned by SHA-256 (D-038); `data/download/face_models.py` fetches them.

The checks take a `FaceEngine`, so unit tests can pass a fake one and run without weights.
"""

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
import onnxruntime as ort
from PIL import Image

from ekyc.checks.pinned import PinnedModel
from ekyc.checks.triton import TritonSession, inference_backend
from ekyc.timing import Timer

# Landmark order from SCRFD, in image coordinates: the eye on the image's left, the eye on the
# image's right, the nose tip, the mouth corner on the image's left, on the image's right.
LEFT_EYE, RIGHT_EYE, NOSE, LEFT_MOUTH, RIGHT_MOUTH = range(5)


@dataclass(frozen=True)
class Face:
    box: tuple[float, float, float, float]  # x1, y1, x2, y2 in pixels
    landmarks: tuple[tuple[float, float], ...]  # five (x, y), order above
    score: float  # detector confidence

    @property
    def area(self) -> float:
        x1, y1, x2, y2 = self.box
        return max(0.0, x2 - x1) * max(0.0, y2 - y1)


@dataclass(frozen=True)
class Pose:
    """Head pose as landmark ratios, scaled by the eye-to-mouth distance and corrected for roll.

    `yaw` > 0: the nose is right of the eye midpoint in the image, which on an unmirrored clip
    is a turn to the applicant's own left. `pitch`: how far down the nose sits between the eyes
    and the mouth; it drops when the applicant looks up. Ratios, not degrees: the liveness check
    compares them to the applicant's own "straight" pose, never to absolute values.
    """

    yaw: float
    pitch: float


def head_pose(face: Face) -> Pose:
    pts = np.asarray(face.landmarks, dtype=np.float64)
    eyes = (pts[LEFT_EYE] + pts[RIGHT_EYE]) / 2
    mouth = (pts[LEFT_MOUTH] + pts[RIGHT_MOUTH]) / 2
    dx, dy = pts[RIGHT_EYE] - pts[LEFT_EYE]
    roll = np.arctan2(dy, dx)
    c, s = np.cos(-roll), np.sin(-roll)
    rot = np.array([[c, -s], [s, c]])
    nose = rot @ (pts[NOSE] - eyes)
    mouth_r = rot @ (mouth - eyes)
    scale = float(np.hypot(*mouth_r))
    mouth_y = float(mouth_r[1])
    if not (scale >= 1e-6 and abs(mouth_y) >= 1e-6):
        return Pose(yaw=0.0, pitch=0.0)
    yaw, pitch = float(nose[0] / scale), float(nose[1] / mouth_y)
    if not (math.isfinite(yaw) and math.isfinite(pitch)):
        return Pose(yaw=0.0, pitch=0.0)
    return Pose(yaw=yaw, pitch=pitch)


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine of two L2-normalised embeddings, in [-1, 1]."""
    return float(np.clip(np.dot(a, b), -1.0, 1.0))


class FaceEngine(Protocol):
    @property
    def version(self) -> str: ...

    def detect(self, img: Image.Image, t: Timer) -> list[Face]:
        """Faces in `img`, the largest first."""
        ...

    def embed(self, img: Image.Image, face: Face, t: Timer) -> np.ndarray:
        """The L2-normalised 512-d embedding of `face`."""
        ...


# What a check's PinnedModel holds: an in-process session or the same model on Triton.
type OnnxSession = ort.InferenceSession | TritonSession


def onnx_session(path: Path) -> OnnxSession:
    """CPU, a fixed thread count (D-038), no graph from anywhere but the pinned file. With
    EKYC_INFERENCE_BACKEND=triton, the same file served by Triton (`ekyc.checks.triton`)."""
    if inference_backend() == "triton":
        return TritonSession.for_file(path)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    opts.inter_op_num_threads = 1
    # SCRFD declares 640 x 640 output shapes; other input sizes run fine but warn
    opts.log_severity_level = 3
    return ort.InferenceSession(
        str(path), sess_options=opts, providers=["CPUExecutionProvider"]
    )


# ArcFace's reference landmarks for a 112 x 112 crop (InsightFace `arcface_dst`).
ARCFACE_REF = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ]
)


def similarity_transform(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """The 2 x 3 rotation + uniform scale + translation that best maps `src` onto `dst`
    (least squares, Umeyama 1991)."""
    src_mean, dst_mean = src.mean(axis=0), dst.mean(axis=0)
    src_c, dst_c = src - src_mean, dst - dst_mean
    u, s, vt = np.linalg.svd(dst_c.T @ src_c / len(src))
    d = np.diag([1.0, np.sign(np.linalg.det(u) * np.linalg.det(vt))])
    rot = u @ d @ vt
    scale = float(np.trace(np.diag(s) @ d) / src_c.var(axis=0).sum())
    shift = dst_mean - scale * rot @ src_mean
    return np.hstack([scale * rot, shift[:, None]])


def align(img: Image.Image, face: Face, size: int = 112) -> Image.Image:
    """The face warped so its landmarks sit on ArcFace's reference points."""
    m = similarity_transform(np.asarray(face.landmarks), ARCFACE_REF * size / 112)
    a_inv = np.linalg.inv(m[:, :2])  # PIL maps output pixels back to input pixels
    t_inv = -a_inv @ m[:, 2]
    coeffs = (a_inv[0, 0], a_inv[0, 1], t_inv[0], a_inv[1, 0], a_inv[1, 1], t_inv[1])
    return img.transform(
        (size, size), Image.Transform.AFFINE, coeffs, Image.Resampling.BILINEAR
    )


def _nms(boxes: np.ndarray, scores: np.ndarray, iou: float) -> list[int]:
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size:
        i = int(order[0])
        keep.append(i)
        xx1 = np.maximum(boxes[i, 0], boxes[order[1:], 0])
        yy1 = np.maximum(boxes[i, 1], boxes[order[1:], 1])
        xx2 = np.minimum(boxes[i, 2], boxes[order[1:], 2])
        yy2 = np.minimum(boxes[i, 3], boxes[order[1:], 3])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
        overlap = inter / (area[i] + area[order[1:]] - inter)
        order = order[1:][overlap <= iou]
    return keep


def decode_scrfd(
    outputs: list[np.ndarray], input_size: int, min_score: float, nms_iou: float
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """SCRFD's raw outputs (scores, box distances, landmark offsets for strides 8, 16, 32;
    two anchors per cell) -> boxes (n, 4), scores (n,), landmarks (n, 5, 2), in input pixels."""
    strides = (8, 16, 32)
    boxes, scores, kps = [], [], []
    for i, stride in enumerate(strides):
        cells = input_size // stride
        ys, xs = np.mgrid[:cells, :cells]
        centers = np.stack([xs, ys], axis=-1).reshape(-1, 2).astype(np.float32) * stride
        centers = np.repeat(centers, 2, axis=0)  # two anchors per cell
        sc = outputs[i].reshape(-1)
        dist = outputs[i + 3].reshape(-1, 4) * stride
        off = outputs[i + 6].reshape(-1, 5, 2) * stride
        keep = sc >= min_score
        c = centers[keep]
        d = dist[keep]
        boxes.append(np.hstack([c - d[:, :2], c + d[:, 2:]]))
        scores.append(sc[keep])
        kps.append(c[:, None, :] + off[keep])
    b, s, k = np.concatenate(boxes), np.concatenate(scores), np.concatenate(kps)
    keep_idx = _nms(b, s, nms_iou) if len(s) else []
    return b[keep_idx], s[keep_idx], k[keep_idx]


DETECTOR = PinnedModel.from_registry(
    "insightface", onnx_session, filename="det_10g.onnx"
)
EMBEDDER = PinnedModel.from_registry(
    "insightface", onnx_session, filename="w600k_r50.onnx"
)


class InsightFace:
    """SCRFD + ArcFace on onnxruntime. `input_size` trades speed for small faces: 640 finds the
    portrait on a card photo; a selfie frame, where the face fills the picture, needs less."""

    def __init__(
        self,
        detector: PinnedModel[OnnxSession] = DETECTOR,
        embedder: PinnedModel[OnnxSession] = EMBEDDER,
        input_size: int = 640,
        min_score: float = 0.5,  # InsightFace's default
        nms_iou: float = 0.4,
    ) -> None:
        self._det, self._rec = detector, embedder
        self.input_size, self.min_score, self.nms_iou = input_size, min_score, nms_iou

    @property
    def version(self) -> str:
        return self._rec.version

    def detect(self, img: Image.Image, t: Timer) -> list[Face]:
        session = self._det.get(t)
        with t.stage("detect"):
            n = self.input_size
            scale = n / max(img.size)
            w, h = max(1, round(img.width * scale)), max(1, round(img.height * scale))
            canvas = np.zeros((n, n, 3), dtype=np.float32)  # padded right and bottom
            canvas[:h, :w] = np.asarray(img.resize((w, h), Image.Resampling.BILINEAR))
            blob = ((canvas - 127.5) / 128.0).transpose(2, 0, 1)[None]  # RGB, NCHW
            outputs = [
                np.asarray(o)
                for o in session.run(None, {session.get_inputs()[0].name: blob})
            ]
            boxes, scores, kps = decode_scrfd(outputs, n, self.min_score, self.nms_iou)
        faces = []
        for i in range(len(scores)):
            x1, y1, x2, y2 = (float(v) for v in boxes[i] / scale)
            faces.append(
                Face(
                    box=(x1, y1, x2, y2),
                    landmarks=tuple((float(x), float(y)) for x, y in kps[i] / scale),
                    score=float(scores[i]),
                )
            )
        return sorted(faces, key=lambda f: f.area, reverse=True)

    def embed(self, img: Image.Image, face: Face, t: Timer) -> np.ndarray:
        session = self._rec.get(t)
        with t.stage("embed"):
            crop = np.asarray(align(img, face), dtype=np.float32)
            blob = ((crop - 127.5) / 127.5).transpose(2, 0, 1)[None]  # RGB, NCHW
            (feat,) = session.run(None, {session.get_inputs()[0].name: blob})
            v: np.ndarray = np.asarray(feat, dtype=np.float64).reshape(-1)
            return v / max(float(np.linalg.norm(v)), 1e-12)
