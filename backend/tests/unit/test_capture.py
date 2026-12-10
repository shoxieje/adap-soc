"""The capture handoff (D-033, D-035): store, card ingest, challenge draw, clip ingest.

Clips are synthesised at run time (tests/media.py), so no video file lives in git.
"""

import io
from collections import Counter
from pathlib import Path

import pytest
from PIL import Image

from ekyc.capture.card import ingest_card
from ekyc.capture.liveness import (
    draw_challenge,
    draw_flash,
    flash_segments,
    ingest_clip,
)
from ekyc.capture.rejection import CaptureRejected
from ekyc.contracts.liveness import MAX_FRAMES
from ekyc.contracts.thresholds import LivenessClip
from ekyc.policy.thresholds import load_thresholds
from ekyc.storage.captures import load_card, load_liveness
from ekyc.storage.store import ImageStore, StoreError, new_ref
from tests.media import make_clip, make_jpeg

CFG = load_thresholds().liveness_clip
COLOURS = ["blue", "red", "white", "green", "blue"]


def flash_times_ending_at(end_ms: int) -> list[tuple[int, int]]:
    return [(end - 500, end) for end in range(end_ms - 2000, end_ms + 1, 500)]


# The five flashes at the end of the default six-second clip.
TIMES = flash_times_ending_at(6000)


@pytest.fixture
def store(tmp_path: Path) -> ImageStore:
    return ImageStore(tmp_path / "store", "test-key")


# ---- store


def test_store_round_trip_and_authentication(store: ImageStore, tmp_path: Path) -> None:
    ref = new_ref("img")
    store.put(ref, b"secret pixels")
    assert store.get(ref) == b"secret pixels"
    blob = next((tmp_path / "store").rglob(ref))
    assert b"secret pixels" not in blob.read_bytes()  # encrypted at rest

    other = ImageStore(tmp_path / "store", "another-key")
    with pytest.raises(StoreError):
        other.get(ref)

    copy = new_ref("img")
    (blob.parent.parent / copy[-2:]).mkdir(exist_ok=True)
    (blob.parent.parent / copy[-2:] / copy).write_bytes(blob.read_bytes())
    with pytest.raises(StoreError):  # a blob moved to another reference fails
        store.get(copy)


def test_store_rejects_path_tricks(store: ImageStore) -> None:
    with pytest.raises(StoreError):
        store.get("../../etc/passwd")


# ---- card


def test_card_is_stored_unchanged(store: ImageStore) -> None:
    data = make_jpeg(1280, 720)
    card = ingest_card(store, data, "front")
    assert load_card(store, card.capture_id) == card
    assert store.get(card.image) == data  # #4 sees exactly what the camera gave
    assert (card.width, card.height, card.mime) == (1280, 720, "image/jpeg")


def test_card_with_exif_is_turned_upright_and_stripped(store: ImageStore) -> None:
    card = ingest_card(store, make_jpeg(1280, 720, exif=True), "back")
    assert (card.width, card.height) == (720, 1280)
    assert not Image.open(io.BytesIO(store.get(card.image))).getexif()


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"not an image", "IMAGE_FORMAT"),
        (make_jpeg(400, 300), "IMAGE_TOO_SMALL"),
    ],
)
def test_card_rejections(store: ImageStore, data: bytes, code: str) -> None:
    with pytest.raises(CaptureRejected) as e:
        ingest_card(store, data, "front")
    assert e.value.code == code


# ---- challenge


def test_challenge_shape() -> None:
    seen: Counter[tuple[str, ...]] = Counter()
    for _ in range(500):
        steps = draw_challenge(CFG)
        actions = [s.action for s in steps]
        assert len(actions) == CFG.challenge_actions + 1
        assert actions[-1] == "straight"
        assert all(a in CFG.challenge_pool for a in actions[:-1])
        assert all(a != b for a, b in zip(actions, actions[1:], strict=False))
        assert all(CFG.gap_ms[0] <= s.gap_ms <= CFG.gap_ms[1] for s in steps[:-1])
        seen[tuple(actions)] += 1
    assert len(seen) == 12  # 3 × 2 × 2 orders with the default pool


def test_flash_shape() -> None:
    for _ in range(200):
        colours = draw_flash(CFG.flash)
        assert len(colours) == CFG.flash.segments
        assert set(colours) <= set(CFG.flash.colours)
        assert all(a != b for a, b in zip(colours, colours[1:], strict=False))


@pytest.mark.parametrize(
    "times",
    [
        pytest.param(TIMES[:-1], id="missing-segment"),
        pytest.param([(3600, 4100), *TIMES[1:]], id="overlap"),
        pytest.param([(2800, 4000), *TIMES[1:]], id="too-long"),
        pytest.param([(3900, 4000), *TIMES[1:]], id="too-short"),
        pytest.param([(3399, 3899), *TIMES[1:]], id="gap"),
        pytest.param(flash_times_ending_at(4499), id="mid-clip"),
        pytest.param(flash_times_ending_at(6501), id="past-end-slack"),
    ],
)
def test_flash_times_off_the_plan_are_rejected(times: list[tuple[int, int]]) -> None:
    with pytest.raises(CaptureRejected) as e:
        flash_segments(COLOURS, times, CFG.flash, duration_ms=6000)
    assert e.value.code == "FLASH_TIMING"


def test_flash_requires_drawn_colours() -> None:
    with pytest.raises(CaptureRejected) as e:
        flash_segments([], [], CFG.flash, duration_ms=6000)
    assert e.value.code == "FLASH_TIMING"


@pytest.mark.parametrize(
    "times",
    [
        pytest.param([(3400, 3900), *TIMES[1:]], id="max-gap"),
        pytest.param(flash_times_ending_at(4500), id="max-tail"),
        pytest.param(flash_times_ending_at(6500), id="max-end-slack"),
    ],
)
def test_flash_accepts_timing_limits(times: list[tuple[int, int]]) -> None:
    segments = flash_segments(COLOURS, times, CFG.flash, duration_ms=6000)
    assert [(s.start_ms, s.end_ms) for s in segments] == times


# ---- clip


@pytest.mark.parametrize(
    ("fmt", "codec"), [("webm", "libvpx"), ("webm", "libvpx-vp9"), ("mp4", "libx264")]
)
def test_clip_becomes_a_liveness_capture(
    store: ImageStore, fmt: str, codec: str
) -> None:
    cap = ingest_clip(
        store,
        make_clip(fmt=fmt, codec=codec),
        make_jpeg(640, 480),
        nonce="n-1",
        challenge=["turn_left", "look_up", "straight"],
        flash=COLOURS,
        flash_times=TIMES,
        cfg=CFG,
    )
    assert load_liveness(store, cap.capture_id) == cap
    assert [(f.colour, f.start_ms, f.end_ms) for f in cap.flash] == [
        (c, a, b) for c, (a, b) in zip(COLOURS, TIMES, strict=True)
    ]
    assert (cap.width, cap.height, cap.decode_fps) == (640, 480, 10)
    assert 5900 <= cap.duration_ms <= 6100
    assert len(cap.frames) == 61  # slots 0..60; the last frame (5967 ms) fills slot 60
    assert cap.frames[0].t_ms == 0
    steps = [b.t_ms - a.t_ms for a, b in zip(cap.frames, cap.frames[1:], strict=False)]
    assert all(60 <= s <= 120 for s in steps)  # real timestamps, near the 100 ms grid
    assert Image.open(io.BytesIO(store.get(cap.frames[0].image))).size == (640, 480)


def test_uneven_recording_keeps_real_timestamps(store: ImageStore) -> None:
    """A 12 fps recording on a 10 fps grid: frames are picked, never duplicated."""
    cap = ingest_clip(
        store,
        make_clip(fps=12),
        make_jpeg(640, 480),
        nonce="n",
        challenge=["straight"],
        flash=COLOURS,
        flash_times=TIMES,
        cfg=CFG,
    )
    times = [f.t_ms for f in cap.frames]
    assert len(set(times)) == len(times)
    recorded = {round(i * 1000 / 12) for i in range(12 * 6)}
    assert set(times) <= recorded  # every frame is a real recorded frame
    assert len(times) >= 55  # a frame exactly between two slots fills only one


@pytest.mark.parametrize(
    ("clip_kwargs", "code"),
    [
        ({"seconds": 16.0}, "CLIP_TOO_LONG"),
        ({"seconds": 1.5}, "CLIP_TOO_SHORT"),
        ({"fps": 6}, "CLIP_FRAME_RATE"),
        ({"size": (480, 360)}, "CLIP_RESOLUTION"),
        ({"drop": lambda t: 2.0 <= t < 2.8}, "CLIP_GAP"),
    ],
)
def test_clip_rejections(
    store: ImageStore, clip_kwargs: dict[str, object], code: str
) -> None:
    with pytest.raises(CaptureRejected) as e:
        ingest_clip(
            store,
            make_clip(**clip_kwargs),  # type: ignore[arg-type]
            make_jpeg(640, 480),
            nonce="n",
            challenge=["straight"],
            flash=COLOURS,
            flash_times=TIMES,
            cfg=CFG,
        )
    assert e.value.code == code
    assert not any(store.root.rglob("cap-*"))  # nothing stored


def test_clip_just_under_the_cap_is_accepted(store: ImageStore) -> None:
    """15 s at 30 fps: the last frame (14967 ms) lands on grid slot 150."""
    cap = ingest_clip(
        store,
        make_clip(seconds=15.0, fps=30),
        make_jpeg(640, 480),
        nonce="n",
        challenge=["straight"],
        flash=COLOURS,
        flash_times=flash_times_ending_at(15000),
        cfg=CFG,
    )
    assert cap.duration_ms <= CFG.cap_s * 1000
    assert len(cap.frames) == CFG.cap_s * CFG.decode_fps + 1


@pytest.mark.parametrize(
    ("size", "code"),
    [
        ((320, 240), "CLIP_RESOLUTION"),  # under min_short_side
        ((2000, 480), "CLIP_RESOLUTION"),  # over MAX_LONG_SIDE
        ((2400, 1600), "CLIP_DECODE"),  # refused by the decoder before it allocates
    ],
)
def test_frames_must_match_the_resolution_bounds_not_just_the_header(
    store: ImageStore, size: tuple[int, int], code: str
) -> None:
    with pytest.raises(CaptureRejected) as e:
        ingest_clip(
            store,
            make_clip(seconds=3.0, fps=10, size=size, declared=(640, 480)),
            make_jpeg(640, 480),
            nonce="n",
            challenge=["straight"],
            flash=COLOURS,
            flash_times=flash_times_ending_at(3000),
            cfg=CFG,
        )
    assert e.value.code == code
    assert not any(store.root.rglob("cap-*"))


def test_garbage_clip_is_rejected(store: ImageStore) -> None:
    with pytest.raises(CaptureRejected) as e:
        ingest_clip(
            store,
            b"\x1a\x45\xdf\xa3 junk",
            make_jpeg(640, 480),
            nonce="n",
            challenge=["straight"],
            flash=COLOURS,
            flash_times=TIMES,
            cfg=CFG,
        )
    assert e.value.code == "CLIP_FORMAT"


def test_liveness_clip_config_is_loaded() -> None:
    assert isinstance(CFG, LivenessClip)
    # Grid slots 0..cap_s*decode_fps must fit a LivenessCapture.
    assert CFG.cap_s * CFG.decode_fps + 1 <= MAX_FRAMES
