"""#6 liveness on the recorded challenge clip (D-035, D-045).

From the `LivenessCapture` (frames at a fixed rate, the challenge, the still) the check finds
the face in every frame. Pose and passive scoring use frames outside the flash window.

- **Active** (`challenge.py`): the poses relative to the still show the challenge's actions,
  in order, with no jump a head cannot make.
- **Identity continuity**: up to `ID_FRAMES` frames, the action peaks first, are the same
  person as the still (ArcFace cosine >= `SAME_PERSON`); the face stays in view and alone.
- **Passive**: LIVE-1's probability of a live face on the near-frontal frames and the
  still; the score is their `PASSIVE_QUANTILE` quantile, so a replay has to look live in most
  frames, not on average.
- **Colour flash** (`flash.py`): cross-correlate the skin's colour relative to one fixed
  background corner with the server's sequence. Search -200 to +600 ms for a delay with
  samples in every segment. Pose and passive scoring use the same margins around the full
  flash window. Weak or missing flash evidence moves a pass to grey for review. The demo
  seed has no flash step.

A failed rule (active, continuity) is `fail` whatever the passive score: those are evidence the
clip is not a live performance. Otherwise the passive score meets the threshold, chosen on the
CelebA-Spoof validation split (L1, single images); until it is tuned the result is `error`.
The rule bounds are stated rules with synthetic unit tests, not measured (D-036).

Evidence names up to four audit frames (an action's peak each, then the least live frame); the
Lead's storage keeps those and the still and deletes the clip (D-035).
"""

from collections.abc import Callable
from typing import Any

import numpy as np
from PIL import Image

from ekyc.checks.base import CheckFailure, check_result, status_from_score
from ekyc.checks.images import load_image
from ekyc.checks.person.challenge import (
    ACTIONS,
    STRAIGHT,
    challenge_reasons,
    label,
    max_step,
    performed_actions,
)
from ekyc.checks.person.faces import Face, FaceEngine, InsightFace, cosine, head_pose
from ekyc.checks.person.flash import flash_lit, flash_response, score_flash
from ekyc.checks.person.spoof import Live1, SpoofModel
from ekyc.contracts.check import CheckInput, CheckResult, CheckStatus
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.captures import load_liveness
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer

MIN_FACE_SHARE = 0.8  # of the analysed frames must show a face
MAX_CROWDED_SHARE = 0.1  # of the analysed frames may show a second face
ID_FRAMES = 8
SAME_PERSON = 0.1928  # ArcFace cosine to the still: #5's grey-zone floor (D-044), 1% of impostors (D-051)
PASSIVE_QUANTILE = 0.25
MIN_PASSIVE_FRAMES = 3
FLASH_BACKGROUND_SHARE = 0.08  # of the frame's short side
FLASH_MIN = 0.5  # a rule, not measured (D-045)
AUDIT_FRAMES = 4


def pick_frames(n: int, most: int) -> list[int]:
    """Indices of at most `most` of `n` frames, spread evenly, first and last included."""
    if n <= most:
        return list(range(n))
    if most < 2:
        return [0][:most]
    return sorted({round(i * (n - 1) / (most - 1)) for i in range(most)})


def _flash_background(
    first: Image.Image, faces: list[Face]
) -> tuple[int, int, int, int] | None:
    """The brightest corner of the first flash-window frame with a face, clear in all frames."""
    width, height = first.size
    size = max(1, round(FLASH_BACKGROUND_SHARE * min(width, height)))
    face_boxes = [face.box for face in faces]
    candidates = [
        (x, y, x + size, y + size)
        for x, y in (
            (0, 0),
            (width - size, 0),
            (0, height - size),
            (width - size, height - size),
        )
        if all(
            x + size <= left or x >= right or y + size <= top or y >= bottom
            for left, top, right, bottom in face_boxes
        )
    ]
    return max(
        candidates,
        key=lambda box: float(np.asarray(first.crop(box)).mean()),
        default=None,
    )


class Liveness:
    name = "liveness"
    number = 6

    def __init__(
        self,
        engine: FaceEngine | None = None,
        spoof: SpoofModel | None = None,
        store: Callable[[], ImageStore] = open_store,
    ) -> None:
        self._engine = engine or InsightFace(input_size=320)  # the face fills a selfie
        self._spoof = spoof or Live1()
        self._store = store
        self.model_version = f"{self._spoof.version}+{self._engine.version}"

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        t = Timer()
        try:
            status, score, reasons, evidence = self._judge(inp, cfg, t)
        except CheckFailure as e:
            status, score, reasons, evidence = "error", None, [e.code], {}
        return check_result(
            self.name,
            cfg,
            t,
            status=status,
            score=score,
            reasons=reasons,
            evidence=evidence,
            model_version=self.model_version,
        )

    def _judge(
        self, inp: CheckInput, cfg: CheckThreshold, t: Timer
    ) -> tuple[CheckStatus, float | None, list[str], dict[str, Any]]:
        clip_id = inp.refs.get("liveness_capture")
        if clip_id is None:
            raise CheckFailure("MISSING_INPUT")
        store = self._store()
        with t.stage("load"):
            try:
                cap = load_liveness(store, clip_id)
            except StoreError, ValueError:
                raise CheckFailure("IMAGE_UNREADABLE")
            if any(a not in (*ACTIONS, STRAIGHT) for a in cap.challenge):
                raise CheckFailure("UNKNOWN_CHALLENGE")
            still = load_image(store, cap.still)
        still_faces = self._engine.detect(still, t)
        if not still_faces:
            raise CheckFailure("NO_FACE")
        ref_face = still_faces[0]
        straight = head_pose(ref_face)

        idx = list(range(len(cap.frames)))
        images: dict[int, Image.Image] = {}
        faces: dict[int, Face] = {}
        pose_idx = []
        flash_idx = []
        flash_faces = []
        crowded = 0
        for i in idx:
            with t.stage("load"):
                images[i] = load_image(store, cap.frames[i].image)
            found = self._engine.detect(images[i], t)
            if found:
                faces[i] = found[0]
                if flash_lit(cap.frames[i].t_ms, cap.flash):
                    flash_idx.append(i)
                    flash_faces.extend(found)
                else:
                    pose_idx.append(i)
            crowded += len(found) > 1

        face_share = len(faces) / len(idx)
        background = (
            _flash_background(images[flash_idx[0]], flash_faces) if flash_idx else None
        )
        flash_samples = []
        if background is not None:
            for i in flash_idx:
                response = flash_response(np.asarray(images[i]), faces[i], background)
                if response is not None:
                    flash_samples.append((cap.frames[i].t_ms, response))
        flash_score, flash_delay, flash_frames = score_flash(flash_samples, cap.flash)

        poses = [head_pose(faces[i]) for i in pose_idx]
        labels = [label(p, straight) for p in poses]
        performed = performed_actions(labels, poses, straight)
        step = max_step(poses, [cap.frames[i].t_ms for i in pose_idx])

        reasons: list[str] = []
        if face_share < MIN_FACE_SHARE:
            reasons.append("FACE_LOST")
        if crowded / len(idx) > MAX_CROWDED_SHARE:
            reasons.append("MULTIPLE_FACES")
        reasons += challenge_reasons(cap.challenge, performed, step)

        peaks = [pose_idx[p.peak] for p in performed]
        id_min = self._identity(still, ref_face, images, faces, peaks, t)
        if id_min is not None and id_min < SAME_PERSON:
            reasons.append("IDENTITY_CHANGED")

        frontal = [pose_idx[k] for k, lab in enumerate(labels) if lab == STRAIGHT]
        passive_idx = frontal if len(frontal) >= MIN_PASSIVE_FRAMES else pose_idx
        p_live = {i: self._spoof.p_real(images[i], faces[i], t) for i in passive_idx}
        p_still = self._spoof.p_real(still, ref_face, t)
        values = [*p_live.values(), p_still]
        score = float(np.quantile(values, PASSIVE_QUANTILE))

        least_live = [min(p_live, key=lambda i: p_live[i])] if p_live else []
        audit = list(dict.fromkeys([*peaks, *least_live]))
        evidence: dict[str, Any] = {
            "liveness_capture": clip_id,
            "frames_analysed": len(idx),
            "face_share": round(face_share, 3),
            "challenge": [a for a in cap.challenge if a != STRAIGHT],
            "performed": [p.action for p in performed],
            "max_pose_step": round(step, 3),
            "identity_min_cosine": None if id_min is None else round(id_min, 4),
            "passive_frames": len(values),
            "passive_quantile": round(score, 4),
            "passive_min": round(min(values), 4),
            "flash_score": None if flash_score is None else round(flash_score, 4),
            "audit_frames": [cap.frames[i].image for i in audit[:AUDIT_FRAMES]],
        }

        status: CheckStatus
        if reasons:
            status = "fail"
        elif cfg.threshold is None:
            status = "error"
            reasons.append("THRESHOLD_NOT_SET")
        else:
            status = status_from_score(score, cfg)
            if status in ("fail", "hard_fail"):
                reasons.append("PASSIVE_SPOOF")

        if cap.flash:
            evidence.update(flash_delay_ms=flash_delay, flash_frames=flash_frames)
            if flash_score is None or flash_score < FLASH_MIN:
                reasons.append("FLASH_RESPONSE_WEAK")
                if status == "pass":
                    status = "grey"
        return status, score, reasons, evidence

    def _identity(
        self,
        still: Image.Image,
        ref_face: Face,
        images: dict[int, Image.Image],
        faces: dict[int, Face],
        peaks: list[int],
        t: Timer,
    ) -> float | None:
        """The lowest cosine between the still and ID_FRAMES frames, the action peaks first."""
        seen = sorted(faces)
        if not seen:
            return None
        rest = [seen[k] for k in pick_frames(len(seen), ID_FRAMES)]
        chosen = list(dict.fromkeys([*peaks, *rest]))[:ID_FRAMES]
        ref = self._engine.embed(still, ref_face, t)
        return min(
            cosine(ref, self._engine.embed(images[i], faces[i], t)) for i in chosen
        )
