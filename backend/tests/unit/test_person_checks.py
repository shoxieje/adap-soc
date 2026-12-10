"""Person checks #5, #6, #7, #9 and their face geometry, without model weights.

The checks run on a real encrypted store with fake face and spoof models: each stored image is
a flat colour, and the fakes look that colour up to know which faces, poses, identities and
liveness the image "shows". The models themselves are smoke-tested against public sample
images by hand (PR); their accuracy is L1's job.
"""

import importlib.util
import io
import math
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest
from PIL import Image

from ekyc.checks.person.challenge import (
    Performed,
    challenge_reasons,
    label,
    max_step,
    performed_actions,
)
from ekyc.checks.person.deepfake import CROP, Deepfake, preprocess
from ekyc.checks.person.duplicate import DuplicateFace, Neighbour, face_index_scope
from ekyc.checks.person.face_match import FaceMatch
from ekyc.checks.person.faces import (
    ARCFACE_REF,
    Face,
    InsightFace,
    Pose,
    align,
    decode_scrfd,
    head_pose,
    onnx_session,
    similarity_transform,
)
from ekyc.checks.person.liveness import Liveness, pick_frames
from ekyc.checks.person.spoof import MEAN, STD, Live1, spoof_crop
from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.capture import CardCapture
from ekyc.contracts.check import CheckInput
from ekyc.contracts.liveness import (
    FLASH_RGB,
    FlashSegment,
    LivenessCapture,
    LivenessFrame,
)
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.captures import load_liveness, new_capture_id, save_capture
from ekyc.storage.store import ImageStore, new_ref
from ekyc.timing import Timer

AS_OF = date(2026, 11, 21)
SAFER = CheckThreshold(direction="higher_is_safer", threshold=0.5, grey_zone=(0.4, 0.5))
RISKIER = CheckThreshold(direction="higher_is_riskier", threshold=0.5)
UNTUNED = CheckThreshold(direction="higher_is_safer", threshold=None)
STRAIGHT = Pose(yaw=0.0, pitch=0.55)


def face_at(pose: Pose, x: float = 0.0, size: float = 1.0) -> Face:
    """A face whose landmarks give `pose` exactly (eye-to-mouth distance 40 * size)."""
    s = 40 * size
    eyes_y, mouth_y = 50.0, 50.0 + s
    return Face(
        box=(x + 20, 20, x + 100 * size, 20 + 110 * size),
        landmarks=(
            (x + 60 - s / 2, eyes_y),
            (x + 60 + s / 2, eyes_y),
            (x + 60 + pose.yaw * s, eyes_y + pose.pitch * s),
            (x + 60 - s / 2.5, mouth_y),
            (x + 60 + s / 2.5, mouth_y),
        ),
        score=0.9,
    )


def person(i: int) -> np.ndarray:
    v = np.zeros(512)
    v[i] = 1.0
    return v


class Scene:
    """What each flat-colour image shows: faces (pose, identity) and how live it looks."""

    def __init__(self, store: ImageStore) -> None:
        self.store = store
        self.shows: dict[tuple[int, int, int], list[tuple[Face, np.ndarray]]] = {}
        self.live: dict[tuple[int, int, int], float] = {}
        self._next = 1

    def image(
        self,
        faces: list[tuple[Pose, int]],
        live: float = 0.95,
        x: float = 0.0,
        *,
        screen_rgb: tuple[int, int, int] | None = None,
    ) -> str:
        colour = (self._next % 256, self._next // 256, 7)
        self._next += 1
        self.shows[colour] = [
            (face_at(p, x=x + 150 * k), person(who)) for k, (p, who) in enumerate(faces)
        ]
        self.live[colour] = live
        out = io.BytesIO()
        img = Image.new("RGB", (320, 240), colour)
        if screen_rgb is not None:
            img.paste((96, 96, 96), (0, 0, 320, 240))
            # The bottom-left corner is brightest before the flash and stays neutral.
            # The top-right corner brightens and changes colour as the screen lights up.
            img.paste((0, 0, 0), (0, 0, 20, 20))
            img.paste((150, 150, 150), (0, 220, 20, 240))
            img.paste(tuple(120 + c // 2 for c in screen_rgb), (300, 0, 320, 20))
            skin = (
                140 + screen_rgb[0] // 4,
                112 + screen_rgb[1] // 4,
                96 + screen_rgb[2] // 4,
            )
            img.paste(skin, (20, 20, 100, 130))
            img.putpixel((160, 0), colour)
        img.save(out, "PNG")
        ref = new_ref("img")
        self.store.put(ref, out.getvalue())
        return ref

    def _key(self, img: Image.Image) -> tuple[int, int, int]:
        px = img.getpixel((160, 0))
        assert isinstance(px, tuple)
        return (int(px[0]), int(px[1]), int(px[2]))

    # FaceEngine
    version = "fake-face/1"

    def detect(self, img: Image.Image, t: Timer) -> list[Face]:
        return [f for f, _ in self.shows[self._key(img)]]

    def embed(self, img: Image.Image, face: Face, t: Timer) -> np.ndarray:
        return next(e for f, e in self.shows[self._key(img)] if f == face)

    # SpoofModel
    def p_real(self, img: Image.Image, face: Face, t: Timer) -> float:
        return self.live[self._key(img)]


@pytest.fixture
def scene(tmp_path: Path) -> Scene:
    return Scene(ImageStore(tmp_path / "store", "test-key"))


def turn(direction: str) -> Pose:
    return {
        "turn_left": Pose(0.35, 0.55),
        "turn_right": Pose(-0.35, 0.55),
        "look_up": Pose(0.0, 0.3),
        "straight": STRAIGHT,
    }[direction]


def clip(
    scene: Scene,
    performed: list[str],
    challenge: list[str] | None = None,
    *,
    hold: int = 4,
    who: int = 1,
    live: float = 0.95,
    swap_at: int | None = None,
    no_face: set[int] | None = None,
    poses: list[Pose] | None = None,
) -> str:
    """A liveness capture whose frames perform `performed` (straight between and after), or
    show `poses` as given."""
    if poses is None:
        poses = [STRAIGHT] * hold
        for action in performed:
            poses += [turn(action)] * hold + [STRAIGHT] * hold
    frames = []
    for i, pose in enumerate(poses):
        identity = who if swap_at is None or i < swap_at else who + 1
        faces = [] if no_face and i in no_face else [(pose, identity)]
        frames.append(LivenessFrame(t_ms=i * 100, image=scene.image(faces, live=live)))
    cap = LivenessCapture(
        capture_id=new_capture_id(),
        session_nonce="n",
        challenge=[*(challenge if challenge is not None else performed), "straight"],
        still=scene.image([(STRAIGHT, who)], live=live),
        frames=frames,
        decode_fps=10,
        duration_ms=len(frames) * 100,
        width=320,
        height=240,
    )
    save_capture(scene.store, cap)
    return cap.capture_id


def card(scene: Scene, faces: list[tuple[Pose, int]]) -> str:
    cap = CardCapture(
        capture_id=new_capture_id(),
        side="front",
        image=scene.image(faces),
        mime="image/png",
        width=320,
        height=240,
        captured_at="2026-11-21T09:00:00Z",  # type: ignore[arg-type]
    )
    save_capture(scene.store, cap)
    return cap.capture_id


def inp(
    case: str = "case-1", *, fields: dict[str, str] | None = None, **refs: str
) -> CheckInput:
    return CheckInput(subject_id=case, as_of=AS_OF, refs=refs, fields=fields or {})


# ---- face geometry


def test_similarity_transform_recovers_a_known_one() -> None:
    a = np.deg2rad(20)
    rot = 1.7 * np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    src = ARCFACE_REF
    dst = src @ rot.T + [12.0, -5.0]
    m = similarity_transform(src, dst)
    assert np.allclose(m[:, :2], rot) and np.allclose(m[:, 2], [12.0, -5.0])


def test_align_puts_the_landmarks_on_arcface_reference_points() -> None:
    # a white dot on each landmark of a face scaled x2 and shifted, then aligned
    lm = ARCFACE_REF * 2 + [40, 30]
    img = Image.new("RGB", (320, 320))
    for x, y in lm:
        img.paste(
            (255, 255, 255), (round(x) - 2, round(y) - 2, round(x) + 3, round(y) + 3)
        )
    landmarks = tuple((float(x), float(y)) for x, y in lm)
    face = Face(box=(0, 0, 1, 1), landmarks=landmarks, score=1.0)
    out = np.asarray(align(img, face).convert("L"))
    for x, y in ARCFACE_REF:
        assert out[round(y), round(x)] > 200


def test_head_pose_reads_turns_and_ignores_roll() -> None:
    assert head_pose(face_at(Pose(0.3, 0.55))).yaw == pytest.approx(0.3)
    assert head_pose(face_at(Pose(0.0, 0.3))).pitch == pytest.approx(0.3)
    f = face_at(Pose(0.3, 0.55))
    c, s = np.cos(0.4), np.sin(0.4)
    rolled = Face(
        box=f.box,
        landmarks=tuple((c * x - s * y, s * x + c * y) for x, y in f.landmarks),
        score=f.score,
    )
    assert head_pose(rolled).yaw == pytest.approx(0.3)
    assert head_pose(rolled).pitch == pytest.approx(0.55)


def test_head_pose_is_always_finite_when_mouth_vertical_offset_is_zero() -> None:
    # mouth midpoint on the same horizontal line as the eyes (mouth_r = (40, 0)): hypot is 40
    # so the scale guard passes, but dividing by mouth_r[1] == 0 gives NaN or inf.
    for nose_y in (50.0, 70.0):
        face = Face(
            box=(20, 20, 140, 120),
            landmarks=(
                (40.0, 50.0),
                (80.0, 50.0),
                (60.0, nose_y),
                (80.0, 50.0),
                (120.0, 50.0),
            ),
            score=0.9,
        )
        p = head_pose(face)
        assert math.isfinite(p.yaw) and math.isfinite(p.pitch)


def test_decode_scrfd_turns_raw_outputs_into_boxes_and_landmarks() -> None:
    n = 64
    outs: list[np.ndarray] = []
    sizes = [(n // s) ** 2 * 2 for s in (8, 16, 32)]
    scores = [np.zeros((k, 1), np.float32) for k in sizes]
    boxes = [np.zeros((k, 4), np.float32) for k in sizes]
    kps = [np.zeros((k, 10), np.float32) for k in sizes]
    # stride 16, cell (row 1, col 2), anchor 0 -> centre (32, 16)
    i = (1 * (n // 16) + 2) * 2
    scores[1][i] = 0.9
    boxes[1][i] = [1, 0.5, 1, 0.5]  # x 16 px: box (16, 8) - (48, 24)
    kps[1][i] = [0.5, 0, -0.5, 0, 0, 0, 0, 0, 0, 0]
    scores[0][3] = 0.2  # below min_score
    outs = [*scores, *boxes, *kps]
    b, s, k = decode_scrfd(outs, n, min_score=0.5, nms_iou=0.4)
    assert s.tolist() == pytest.approx([0.9])
    assert b[0].tolist() == pytest.approx([16, 8, 48, 24])
    assert k[0][:2].reshape(-1).tolist() == pytest.approx([40, 16, 24, 16])


def test_spoof_crop_is_2_7_times_the_box_shifted_inside_the_image() -> None:
    img = Image.new("RGB", (400, 400))
    img.paste((255, 255, 255), (200, 0, 400, 400))  # right half white
    face = Face(box=(150, 150, 250, 250), landmarks=((0, 0),) * 5, score=1.0)
    assert spoof_crop(img, face).size == (80, 80)
    # 2.7 x 100 = 270 around a face in the corner: shifted to x 0-270, not clipped to 0-185,
    # so it keeps its shape and reaches 70 px into the white half
    edge = Face(box=(0, 0, 100, 100), landmarks=((0, 0),) * 5, score=1.0)
    crop = np.asarray(spoof_crop(img, edge).convert("L"), dtype=float) / 255
    assert crop.shape == (80, 80)
    assert crop.mean() == pytest.approx(70 / 270, abs=0.03)


def test_live1_reads_a_224_rgb_imagenet_crop_and_returns_p_live() -> None:
    seen: list[np.ndarray] = []

    class Session:
        def get_inputs(self) -> list[object]:
            return [type("I", (), {"name": "input"})()]

        def run(self, _: object, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
            seen.append(feeds["input"])
            return [np.array([[0.2, 0.8]], dtype=np.float32)]  # [spoof, live]

    class Pinned:
        version = "LIVE-1/r02"

        def get(self, t: Timer) -> Session:
            return Session()

    img = Image.new("RGB", (400, 400), (255, 0, 0))  # pure red
    face = Face(box=(150, 150, 250, 250), landmarks=((0, 0),) * 5, score=1.0)
    p = Live1(Pinned()).p_real(img, face, Timer())  # type: ignore[arg-type]
    assert p == pytest.approx(0.8)
    (x,) = seen
    assert x.shape == (1, 3, 224, 224) and x.dtype == np.float32
    # RGB order and ImageNet normalisation: red is channel 0
    assert x[0, 0].mean() == pytest.approx((1 - MEAN[0]) / STD[0], abs=1e-4)
    assert x[0, 2].mean() == pytest.approx((0 - MEAN[2]) / STD[2], abs=1e-4)


def test_pick_frames_spreads_evenly_and_keeps_the_ends() -> None:
    assert pick_frames(5, 80) == [0, 1, 2, 3, 4]
    picked = pick_frames(151, 80)
    assert len(picked) == 80 and picked[0] == 0 and picked[-1] == 150


# ---- the challenge (6b)


def test_labels_relative_to_the_applicants_straight_pose() -> None:
    assert label(STRAIGHT, STRAIGHT) == "straight"
    assert label(Pose(0.2, 0.55), STRAIGHT) == "turn_left"  # nose to image right
    assert label(Pose(-0.2, 0.55), STRAIGHT) == "turn_right"
    assert label(Pose(0.0, 0.4), STRAIGHT) == "look_up"
    assert label(Pose(0.1, 0.55), STRAIGHT) is None  # half a turn: in between
    # someone whose straight pose is a little off still reads straight at that pose
    assert label(Pose(0.08, 0.6), Pose(0.08, 0.6)) == "straight"


def _run(*steps: tuple[str, int]) -> tuple[list[str | None], list[Pose]]:
    poses = [turn(a) for a, n in steps for _ in range(n)]
    return [label(p, STRAIGHT) for p in poses], poses


def test_performed_actions_need_a_hold_and_merge_repeats() -> None:
    labels, poses = _run(
        ("straight", 3), ("turn_left", 1), ("straight", 2),  # a flick: not held
        ("turn_left", 3), ("straight", 1), ("turn_left", 2),  # a repeat: one action
        ("look_up", 3), ("straight", 2),
    )  # fmt: skip
    done = performed_actions(labels, poses, STRAIGHT)
    assert [p.action for p in done] == ["turn_left", "look_up"]
    assert labels[done[0].peak] == "turn_left"


def test_challenge_reasons() -> None:
    asked = ["turn_left", "look_up", "turn_right", "straight"]
    did = [Performed(a, 0) for a in ["turn_left", "look_up", "turn_right"]]
    assert challenge_reasons(asked, did, 0.1) == []
    assert challenge_reasons(asked, did[::-1], 0.1) == ["CHALLENGE_WRONG_ORDER"]
    assert challenge_reasons(asked, did[:2], 0.1) == ["CHALLENGE_NOT_PERFORMED"]
    assert challenge_reasons(asked, did, 0.9) == ["POSE_JUMP"]


def test_max_step_is_per_100_ms_and_a_long_face_gap_is_not_scaled() -> None:
    poses = [STRAIGHT, Pose(0.6, 0.55), Pose(0.6, 0.55)]
    assert max_step(poses, [0, 100, 200]) == pytest.approx(0.6)
    assert max_step(poses, [0, 400, 500]) == pytest.approx(0.15)  # a dropped frame
    # no face for 600 ms: the face must come back about where it left
    assert max_step(poses, [0, 600, 700]) == pytest.approx(0.6)
    back = [STRAIGHT, Pose(0.05, 0.55)]
    assert max_step(back, [0, 900]) == pytest.approx(0.05)  # lost a moment, came back


# ---- #6 liveness


def liveness(scene: Scene) -> Liveness:
    return Liveness(engine=scene, spoof=scene, store=lambda: scene.store)


ASKED = ["turn_left", "look_up", "turn_right"]


def with_flash(
    scene: Scene,
    capture_id: str,
    *,
    responds: bool,
    pose: Pose = STRAIGHT,
    live: float = 0.95,
) -> str:
    cap = load_liveness(scene.store, capture_id)
    start = cap.duration_ms + 150
    colours = ("blue", "red", "white", "green", "red")
    segments = [
        FlashSegment(
            colour=colour, start_ms=start + 500 * i, end_ms=start + 500 * (i + 1)
        )
        for i, colour in enumerate(colours)
    ]
    frames = list(cap.frames)
    for offset in range(-150, 3100, 100):
        segment = (offset - 200) // 500
        rgb = (
            FLASH_RGB[colours[segment]]
            if responds and 0 <= segment < len(colours)
            else None
        )
        # Keep a stable background even before and after the delayed response in live clips.
        if responds and rgb is None:
            rgb = (0, 0, 0)
        frames.append(
            LivenessFrame(
                t_ms=start + offset,
                image=scene.image([(pose, 1)], live=live, screen_rgb=rgb),
            )
        )
    flashed = cap.model_copy(
        update={
            "capture_id": new_capture_id(),
            "frames": frames,
            "flash": segments,
            "duration_ms": start + 3100,
        }
    )
    save_capture(scene.store, flashed)
    return flashed.capture_id


def test_liveness_weak_flash_moves_a_pass_to_grey(scene: Scene) -> None:
    capture_id = with_flash(scene, clip(scene, ASKED), responds=False)

    res = liveness(scene).run(inp(liveness_capture=capture_id), SAFER)

    assert res.status == "grey"
    assert res.reasons == ["FLASH_RESPONSE_WEAK"]
    assert res.evidence["flash_score"] == 0.0
    assert res.evidence["flash_frames"] == 25


def test_liveness_strong_flash_keeps_a_pass(scene: Scene) -> None:
    capture_id = with_flash(scene, clip(scene, ASKED), responds=True)

    res = liveness(scene).run(inp(liveness_capture=capture_id), SAFER)

    assert res.status == "pass"
    assert res.reasons == []
    assert res.evidence["flash_score"] > 0.95
    assert res.evidence["flash_delay_ms"] == pytest.approx(200, abs=50)
    assert res.evidence["flash_frames"] == 25


def test_liveness_flash_needs_a_corner_clear_in_every_frame(scene: Scene) -> None:
    capture_id = with_flash(scene, clip(scene, ASKED), responds=False)
    cap = load_liveness(scene.store, capture_id)
    # The face covers the upper corners in one frame and the lower corners in another.
    for frame, box in zip(
        cap.frames[-2:], [(0, 0, 320, 130), (0, 20, 320, 240)], strict=True
    ):
        with Image.open(io.BytesIO(scene.store.get(frame.image))) as image:
            key = scene._key(image)
        [(face, embedding)] = scene.shows[key]
        scene.shows[key] = [(replace(face, box=box), embedding)]

    res = liveness(scene).run(inp(liveness_capture=capture_id), SAFER)

    assert res.status == "grey"
    assert res.reasons == ["FLASH_RESPONSE_WEAK"]
    assert res.evidence["flash_score"] is None
    assert res.evidence["flash_frames"] == 0


@pytest.mark.parametrize("responds", [True, False])
def test_liveness_flash_keeps_a_failed_challenge_failed(
    scene: Scene, responds: bool
) -> None:
    capture_id = with_flash(scene, clip(scene, [], ASKED), responds=responds)

    res = liveness(scene).run(inp(liveness_capture=capture_id), SAFER)

    assert res.status == "fail"
    expected = ["CHALLENGE_NOT_PERFORMED"]
    if not responds:
        expected.append("FLASH_RESPONSE_WEAK")
    assert res.reasons == expected


def test_liveness_flash_frames_are_excluded_from_passive(scene: Scene) -> None:
    capture_id = with_flash(scene, clip(scene, ASKED), responds=True, live=0.1)

    res = liveness(scene).run(inp(liveness_capture=capture_id), SAFER)

    assert res.status == "pass"
    assert res.score == pytest.approx(0.95)
    assert res.evidence["passive_frames"] == 17  # four straight holds plus the still
    assert res.evidence["frames_analysed"] == 61


def test_liveness_flash_frames_are_excluded_from_pose(scene: Scene) -> None:
    capture_id = with_flash(
        scene, clip(scene, ASKED), responds=True, pose=Pose(0.8, 0.55)
    )

    res = liveness(scene).run(inp(liveness_capture=capture_id), SAFER)

    assert res.status == "pass", res.reasons
    assert res.evidence["performed"] == ASKED
    assert res.evidence["max_pose_step"] == pytest.approx(0.35)


def test_a_performed_challenge_by_a_live_person_passes(scene: Scene) -> None:
    res = liveness(scene).run(inp(liveness_capture=clip(scene, ASKED)), SAFER)
    assert res.status == "pass", res.reasons
    assert res.score == pytest.approx(0.95)
    assert res.evidence["performed"] == ASKED
    assert res.evidence["flash_score"] is None
    assert "FLASH_RESPONSE_WEAK" not in res.reasons
    assert 1 <= len(res.evidence["audit_frames"]) <= 4
    assert res.model_version == "fake-face/1+fake-face/1"


def test_a_photo_held_still_does_not_perform_the_challenge(scene: Scene) -> None:
    res = liveness(scene).run(inp(liveness_capture=clip(scene, [], ASKED)), SAFER)
    assert res.status == "fail"
    assert res.reasons == ["CHALLENGE_NOT_PERFORMED"]


def test_a_replayed_clip_of_another_challenge_is_in_the_wrong_order(
    scene: Scene,
) -> None:
    old = ["turn_right", "look_up", "turn_left"]
    res = liveness(scene).run(inp(liveness_capture=clip(scene, old, ASKED)), SAFER)
    assert res.status == "fail" and res.reasons == ["CHALLENGE_WRONG_ORDER"]


def test_a_splice_in_a_full_length_clip_is_a_pose_jump(scene: Scene) -> None:
    # 150 frames (15 s): left straight into right, a jump no head makes in 100 ms. Every
    # frame is read: sampling every other frame would have put the jump 200 ms apart.
    run = 25
    poses = [turn(a) for a in ["straight", "turn_left", "turn_right", "straight", "look_up",
                               "straight"] for _ in range(run)]  # fmt: skip
    asked = ["turn_left", "turn_right", "look_up"]
    res = liveness(scene).run(
        inp(liveness_capture=clip(scene, asked, asked, poses=poses)), SAFER
    )
    assert res.evidence["frames_analysed"] == 150
    assert res.status == "fail" and res.reasons == ["POSE_JUMP"]


def test_a_splice_across_blank_frames_is_caught(scene: Scene) -> None:
    # 60 frames (6 s): turn_left -> 5 blank frames (600 ms gap) -> turn_right. Face share is
    # 55/60 (~0.92 >= 0.8), so the clip passes MIN_FACE_SHARE, yet jumps poses across the gap.
    segments = [
        ("straight", 10),
        ("turn_left", 10),
        ("straight", 5),  # replaced with no_face below
        ("turn_right", 10),
        ("straight", 5),
        ("look_up", 10),
        ("straight", 10),
    ]
    poses = [turn(a) for a, n in segments for _ in range(n)]
    asked = ["turn_left", "turn_right", "look_up"]
    res = liveness(scene).run(
        inp(
            liveness_capture=clip(
                scene, asked, asked, poses=poses, no_face=set(range(20, 25))
            )
        ),
        SAFER,
    )
    assert res.evidence["frames_analysed"] == 60
    assert res.evidence["face_share"] >= 0.8
    assert res.status == "fail" and res.reasons == ["POSE_JUMP"]


def test_another_person_mid_clip_is_caught(scene: Scene) -> None:
    res = liveness(scene).run(
        inp(liveness_capture=clip(scene, ASKED, swap_at=10)), SAFER
    )
    assert res.status == "fail" and "IDENTITY_CHANGED" in res.reasons


def test_a_face_out_of_view_is_a_fail(scene: Scene) -> None:
    hidden = set(range(0, 28, 2))  # half the frames
    res = liveness(scene).run(
        inp(liveness_capture=clip(scene, ASKED, no_face=hidden)), SAFER
    )
    assert res.status == "fail" and "FACE_LOST" in res.reasons


def test_a_screen_replay_is_judged_by_the_passive_threshold(scene: Scene) -> None:
    res = liveness(scene).run(inp(liveness_capture=clip(scene, ASKED, live=0.1)), SAFER)
    assert res.status == "fail" and res.reasons == ["PASSIVE_SPOOF"]
    assert res.score == pytest.approx(0.1)


def test_liveness_untuned_is_error_with_its_score(scene: Scene) -> None:
    res = liveness(scene).run(inp(liveness_capture=clip(scene, ASKED)), UNTUNED)
    assert res.status == "error" and res.reasons == ["THRESHOLD_NOT_SET"]
    assert res.score == pytest.approx(0.95)


def test_liveness_without_a_capture_is_error(scene: Scene) -> None:
    res = liveness(scene).run(inp(), SAFER)
    assert res.status == "error" and res.reasons == ["MISSING_INPUT"]


# ---- #5 face match


def face_match(scene: Scene) -> FaceMatch:
    return FaceMatch(engine=scene, store=lambda: scene.store)


def test_the_same_person_on_the_card_and_in_the_clip_matches(scene: Scene) -> None:
    refs = inp(
        card_front=card(scene, [(STRAIGHT, 1)]), liveness_capture=clip(scene, ASKED)
    )
    res = face_match(scene).run(refs, SAFER)
    assert res.status == "pass" and res.score == pytest.approx(1.0)


def test_another_person_does_not_match(scene: Scene) -> None:
    refs = inp(
        card_front=card(scene, [(STRAIGHT, 2)]), liveness_capture=clip(scene, ASKED)
    )
    res = face_match(scene).run(refs, SAFER)
    assert res.status == "fail" and res.score == 0.0


def test_a_second_face_on_the_card_photo_goes_to_review(scene: Scene) -> None:
    # the applicant behind the card: matching against it would always pass
    refs = inp(
        card_front=card(scene, [(STRAIGHT, 2), (STRAIGHT, 1)]),
        liveness_capture=clip(scene, ASKED),
    )
    res = face_match(scene).run(refs, SAFER)
    assert res.status == "error" and res.reasons == ["MULTIPLE_FACES_ON_CARD"]


def test_face_match_untuned_reports_its_score_as_error(scene: Scene) -> None:
    refs = inp(
        card_front=card(scene, [(STRAIGHT, 1)]), liveness_capture=clip(scene, ASKED)
    )
    res = face_match(scene).run(refs, UNTUNED)
    assert res.status == "error" and res.reasons == ["THRESHOLD_NOT_SET"]
    assert res.score == pytest.approx(1.0)


def test_a_missing_model_is_error_never_a_pass(scene: Scene, tmp_path: Path) -> None:
    missing = PinnedModel(
        "insightface", "buffalo_l", "x.onnx", "0" * 64, onnx_session, root=tmp_path
    )
    check = FaceMatch(engine=InsightFace(missing, missing), store=lambda: scene.store)
    refs = inp(
        card_front=card(scene, [(STRAIGHT, 1)]), liveness_capture=clip(scene, ASKED)
    )
    res = check.run(refs, SAFER)
    assert res.status == "error" and res.reasons == ["MODEL_MISSING"]


# ---- #9 duplicate face


class MemoryIndex:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str | None, np.ndarray]] = []

    def _nearest(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        exclude_case: str,
        id_number: str | None,
    ) -> Neighbour | None:
        hits = [
            Neighbour(case, float(np.dot(e, embedding)))
            for case, idn, e in self.rows
            if case != exclude_case and not (id_number and idn == id_number)
        ]
        return max(hits, key=lambda n: n.cosine, default=None)

    def _enrol(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        case_id: str,
        capture_id: str,
        id_number: str | None,
    ) -> None:
        self.rows.append((case_id, id_number, embedding))

    def search_and_enrol(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        case_id: str,
        capture_id: str,
        id_number: str | None,
    ) -> Neighbour | None:
        near = self._nearest(
            embedding,
            model_version=model_version,
            exclude_case=case_id,
            id_number=id_number,
        )
        self._enrol(
            embedding,
            model_version=model_version,
            case_id=case_id,
            capture_id=capture_id,
            id_number=id_number,
        )
        return near


def test_the_same_face_under_another_id_number_is_a_duplicate(scene: Scene) -> None:
    check = DuplicateFace(engine=scene, store=lambda: scene.store)
    index = MemoryIndex()
    with face_index_scope(index):
        first = check.run(
            inp(
                "case-a",
                fields={"id_number": "001"},
                liveness_capture=clip(scene, ASKED),
            ),
            RISKIER,
        )
        again = check.run(
            inp(
                "case-b",
                fields={"id_number": "001"},
                liveness_capture=clip(scene, ASKED),
            ),
            RISKIER,
        )
        other = check.run(
            inp(
                "case-c",
                fields={"id_number": "002"},
                liveness_capture=clip(scene, ASKED),
            ),
            RISKIER,
        )
    assert first.status == "pass" and first.evidence["nearest_case"] is None
    assert again.status == "pass"  # the same ID number: a returning applicant
    assert other.status == "fail" and other.evidence["nearest_case"] in {
        "case-a",
        "case-b",
    }
    assert len(index.rows) == 3


def test_duplicate_face_without_an_index_is_error(scene: Scene) -> None:
    check = DuplicateFace(engine=scene, store=lambda: scene.store)
    res = check.run(inp(liveness_capture=clip(scene, ASKED)), RISKIER)
    assert res.status == "error" and res.reasons == ["FACE_INDEX_UNAVAILABLE"]


# ---- #7 deepfake


def test_deepfake_preprocess_matches_the_model_card() -> None:
    blob = preprocess(Image.new("RGB", (640, 480), (255, 255, 255)))
    assert blob.shape == (1, 3, CROP, CROP)
    # white after CLIP normalisation: (1 - mean) / std per channel
    assert blob[0, :, 0, 0] == pytest.approx([1.9303, 2.0749, 2.1459], abs=1e-3)


def test_deepfake_scores_the_median_of_the_still_and_frames(scene: Scene) -> None:
    scores = iter([0.9, 0.1, 0.2, 0.3, 0.8, 0.1, 0.2, 0.2, 0.9])

    class Fixed(Deepfake):
        def p_fake(self, img: Image.Image, t: Timer) -> float:
            return next(scores)

    res = Fixed(store=lambda: scene.store).run(
        inp(liveness_capture=clip(scene, ASKED)), RISKIER
    )
    assert res.evidence["images_scored"] == 9  # the still + 8 frames
    assert res.score == pytest.approx(0.2) and res.status == "pass"


# ---- eval/l1/person_golden


def _load_person_golden() -> ModuleType:
    path = Path(__file__).resolve().parents[3] / "eval" / "l1" / "person_golden.py"
    spec = importlib.util.spec_from_file_location("person_golden", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_person_golden_auc_averages_ties_independent_of_row_order() -> None:
    mod = _load_person_golden()
    # Two no-face ties at 0.0 (one attack, one bona fide) plus two separated rows:
    # pairs (pos, neg) = (0.0,0.0)=0.5, (0.0,0.8)=1, (0.2,0.0)=0, (0.2,0.8)=1 -> 2.5/4 = 0.625.
    y = np.array([1, 0, 1, 0])
    s = np.array([0.0, 0.0, 0.2, 0.8])
    fwd = mod._metrics(y, s, "higher_is_safer", None)["roc_auc"]
    rev = mod._metrics(y[::-1], s[::-1], "higher_is_safer", None)["roc_auc"]
    assert fwd == pytest.approx(0.625)
    assert rev == pytest.approx(0.625)

    # All-tied scores must give 0.5 regardless of label order or direction.
    zeros = np.zeros(4)
    for direction in ("higher_is_safer", "higher_is_riskier"):
        a = mod._metrics(np.array([1, 1, 0, 0]), zeros, direction, None)["roc_auc"]
        b = mod._metrics(np.array([0, 0, 1, 1]), zeros, direction, None)["roc_auc"]
        assert a == pytest.approx(0.5)
        assert b == pytest.approx(0.5)
