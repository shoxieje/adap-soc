"""The liveness challenge and the recorded clip (D-035): the Lead's side of the #6 handoff.

`draw_challenge()` picks the actions a session asks for and `draw_flash()` its colour sequence
(D-045). `ingest_clip()` turns the uploaded clip, the still and the browser's flash times into a
`LivenessCapture` M1's checks read. Every rejection happens here,
before any check runs, cheapest test first: size, container, codec and resolution from the
header; the duration by demuxing packets (no decode; a MediaRecorder WebM header carries no
duration and an MP4 header can lie); the flash timing near the end of the clip; then a
bounded decode.

Frames are picked on a fixed grid (`decode_fps`): each grid slot takes the decoded frame whose
timestamp is nearest, within half a slot. A slot with no frame stays empty and no frame is ever
duplicated, so a frozen or spliced recording shows as a gap instead of being papered over.
"""

import io
import secrets
import time
from dataclasses import dataclass
from fractions import Fraction

import av
from PIL import Image

from ekyc.capture.images import check_image
from ekyc.capture.rejection import CaptureRejected
from ekyc.contracts.liveness import (
    MAX_FRAMES,
    FlashSegment,
    LivenessCapture,
    LivenessFrame,
)
from ekyc.contracts.thresholds import FlashSettings, LivenessClip
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, new_ref

FINAL_ACTION = "straight"
MAX_CLIP_BYTES = 16 * 1024 * 1024
MAX_LONG_SIDE = 1920
_FORMATS = {"matroska,webm", "mov,mp4,m4a,3gp,3g2,mj2"}
_CODECS = {"vp8", "vp9", "h264"}
MAX_PACKET_RATE = 60  # per second of the cap
MIN_FRAME_RATE = 10  # mean, over the clip
MAX_GAP_MS = 500
MAX_EMPTY_SLOTS = 0.2
DECODE_WALL_S = 20.0
FRAME_JPEG_QUALITY = 95
# A reported flash segment may last this share of `segment_ms` either way: a busy phone paints
# late, but a segment far off the plan was not shown as drawn.
FLASH_SEGMENT_SLACK = 0.5
FLASH_MAX_GAP_MS = 100
FLASH_END_SLACK_MS = 500  # recorder start and the first frame's timestamp can differ
FLASH_MAX_TAIL_MS = 1500


@dataclass(frozen=True)
class ChallengeStep:
    action: str
    gap_ms: int  # pause before the next action; 0 after "straight"


def draw_challenge(
    cfg: LivenessClip, rng: secrets.SystemRandom | None = None
) -> list[ChallengeStep]:
    """`challenge_actions` actions from the pool, no action twice in a row, then "straight"."""
    rng = rng or secrets.SystemRandom()
    actions: list[str] = []
    for _ in range(cfg.challenge_actions):
        options = [a for a in cfg.challenge_pool if not actions or a != actions[-1]]
        actions.append(rng.choice(options))
    lo, hi = cfg.gap_ms
    steps = [ChallengeStep(a, rng.randint(lo, hi)) for a in actions]
    return [*steps, ChallengeStep(FINAL_ACTION, 0)]


def draw_flash(
    cfg: FlashSettings, rng: secrets.SystemRandom | None = None
) -> list[str]:
    """`segments` colours from the pool, no colour twice in a row (D-045)."""
    rng = rng or secrets.SystemRandom()
    colours: list[str] = []
    for _ in range(cfg.segments):
        colours.append(
            rng.choice([c for c in cfg.colours if not colours or c != colours[-1]])
        )
    return colours


def flash_segments(
    colours: list[str],
    times: list[tuple[int, int]],
    cfg: FlashSettings,
    duration_ms: int,
) -> list[FlashSegment]:
    """Validate a nonempty flash sequence with short gaps and an end near the clip's end."""
    if not colours or len(times) != len(colours):
        raise CaptureRejected(
            "FLASH_TIMING", f"{len(times)} of {len(colours)} segments"
        )
    tail_ms = duration_ms - times[-1][1]
    if not -FLASH_END_SLACK_MS <= tail_ms <= FLASH_MAX_TAIL_MS:
        raise CaptureRejected(
            "FLASH_TIMING", f"flash ends {tail_ms} ms before clip end"
        )

    lo = cfg.segment_ms * (1 - FLASH_SEGMENT_SLACK)
    hi = cfg.segment_ms * (1 + FLASH_SEGMENT_SLACK)
    previous_end = None
    for start, end in times:
        if start < 0 or not lo <= end - start <= hi:
            raise CaptureRejected("FLASH_TIMING", f"segment {start}-{end} ms")
        if (
            previous_end is not None
            and not 0 <= start - previous_end <= FLASH_MAX_GAP_MS
        ):
            raise CaptureRejected(
                "FLASH_TIMING", f"segment starts at {start} ms after {previous_end} ms"
            )
        previous_end = end
    return [
        FlashSegment(colour=c, start_ms=s, end_ms=e)
        for c, (s, e) in zip(colours, times, strict=True)
    ]


@dataclass(frozen=True)
class _Probe:
    first_pts: int
    time_base: Fraction
    duration_ms: int
    packets: int


def _check_resolution(width: int, height: int, cfg: LivenessClip) -> None:
    short, long = sorted((width, height))
    if short < cfg.min_short_side or long > MAX_LONG_SIDE:
        raise CaptureRejected("CLIP_RESOLUTION", f"{width}x{height}")


def _probe(clip: bytes, cfg: LivenessClip) -> _Probe:
    try:
        with av.open(io.BytesIO(clip), mode="r") as container:
            if container.format.name not in _FORMATS:
                raise CaptureRejected("CLIP_FORMAT", container.format.name)
            if len(container.streams.video) != 1:
                raise CaptureRejected(
                    "CLIP_STREAMS", f"{len(container.streams.video)} video streams"
                )
            stream = container.streams.video[0]
            ctx = stream.codec_context
            if ctx.name not in _CODECS:
                raise CaptureRejected("CLIP_CODEC", ctx.name)
            _check_resolution(ctx.width, ctx.height, cfg)
            if stream.time_base is None:
                raise CaptureRejected("CLIP_TIMESTAMPS", "no time base")
            pts = [p.pts for p in container.demux(stream) if p.pts is not None]
            time_base = Fraction(
                stream.time_base.numerator, stream.time_base.denominator
            )
    except av.error.FFmpegError as e:
        raise CaptureRejected("CLIP_FORMAT", str(e))

    if len(pts) < 2 or len(set(pts)) != len(pts):
        raise CaptureRejected("CLIP_TIMESTAMPS", "missing or repeated timestamps")
    pts.sort()
    span_ms = float((pts[-1] - pts[0]) * time_base) * 1000
    duration_ms = round(span_ms * len(pts) / (len(pts) - 1))  # + one mean interval
    if duration_ms > cfg.cap_s * 1000:
        raise CaptureRejected("CLIP_TOO_LONG", f"{duration_ms} ms")
    if duration_ms < cfg.min_s * 1000:
        raise CaptureRejected("CLIP_TOO_SHORT", f"{duration_ms} ms")
    if len(pts) > cfg.cap_s * MAX_PACKET_RATE:
        raise CaptureRejected("CLIP_FRAME_RATE", f"{len(pts)} packets")
    if len(pts) * 1000 / duration_ms < MIN_FRAME_RATE:
        raise CaptureRejected(
            "CLIP_FRAME_RATE", f"{len(pts)} frames in {duration_ms} ms"
        )
    return _Probe(pts[0], time_base, duration_ms, len(pts))


def upright(frame: av.VideoFrame) -> Image.Image:
    """The frame as the applicant held the phone. An iPhone MP4 carries a display matrix;
    Chrome's WebM frames are already upright. Never mirrored."""
    img: Image.Image = frame.to_image()  # type: ignore[no-untyped-call]
    rotation = round(frame.rotation) % 360
    return img.rotate(rotation, expand=True) if rotation else img


def _jpeg(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=FRAME_JPEG_QUALITY)
    return out.getvalue()


@dataclass
class _Slot:
    distance_ms: float
    t_ms: int
    jpeg: bytes


def _decode_on_grid(
    clip: bytes, probe: _Probe, cfg: LivenessClip
) -> tuple[dict[int, _Slot], tuple[int, int]]:
    """The header's frame size can lie: the decoder refuses a frame over MAX_LONG_SIDE² pixels
    before allocating it, and every decoded frame is held to the same bounds as the header."""
    slot_ms = 1000 / cfg.decode_fps
    slots: dict[int, _Slot] = {}
    size: tuple[int, int] | None = None
    started = time.monotonic()
    decoded = 0
    try:
        with av.open(io.BytesIO(clip), mode="r") as container:
            stream = container.streams.video[0]
            stream.codec_context.options = {"max_pixels": str(MAX_LONG_SIDE**2)}
            for frame in container.decode(stream):
                _check_resolution(frame.width, frame.height, cfg)
                decoded += 1
                if decoded > 2 * probe.packets:
                    raise CaptureRejected("CLIP_DECODE", "more frames than packets")
                if time.monotonic() - started > DECODE_WALL_S:
                    raise CaptureRejected("CLIP_DECODE", "decode took too long")
                if frame.pts is None:
                    continue
                t_ms = float((frame.pts - probe.first_pts) * probe.time_base) * 1000
                k = round(t_ms / slot_ms)
                distance = abs(t_ms - k * slot_ms)
                if k < 0 or (k in slots and slots[k].distance_ms <= distance):
                    continue
                img = upright(frame)
                if size is None:
                    size = img.size
                elif img.size != size:
                    # Chrome lowers the resolution mid-stream under CPU pressure.
                    if img.width * img.height < size[0] * size[1] / 2:
                        raise CaptureRejected("CLIP_RESOLUTION", "resolution dropped")
                    img = img.resize(size)
                slots[k] = _Slot(distance, round(t_ms), _jpeg(img))
    except av.error.FFmpegError as e:
        raise CaptureRejected("CLIP_DECODE", str(e))
    if size is None:
        raise CaptureRejected("CLIP_DECODE", "no frames")
    return slots, size


def ingest_clip(
    store: ImageStore,
    clip: bytes,
    still: bytes,
    *,
    nonce: str,
    challenge: list[str],
    flash: list[str],
    flash_times: list[tuple[int, int]],
    cfg: LivenessClip,
) -> LivenessCapture:
    """Validate and decode the clip, store the frames, the still and the `LivenessCapture`.

    Raises `CaptureRejected`; nothing is stored then.
    """
    if len(clip) > MAX_CLIP_BYTES:
        raise CaptureRejected("CLIP_TOO_LARGE", f"{len(clip)} bytes")
    still_image = check_image(still, min_short_side=cfg.min_short_side)
    probe = _probe(clip, cfg)
    segments = flash_segments(flash, flash_times, cfg.flash, probe.duration_ms)
    slots, (width, height) = _decode_on_grid(clip, probe, cfg)

    keys = sorted(slots)
    if len(keys) > MAX_FRAMES:
        raise CaptureRejected("CLIP_TOO_LONG", f"{len(keys)} frames")
    times = [slots[k].t_ms for k in keys]
    gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
    if gaps and max(gaps) > MAX_GAP_MS:
        raise CaptureRejected("CLIP_GAP", f"{max(gaps)} ms without a frame")
    expected = keys[-1] - keys[0] + 1
    if (expected - len(keys)) / expected > MAX_EMPTY_SLOTS:
        raise CaptureRejected("CLIP_GAP", f"{expected - len(keys)} of {expected} empty")

    t0 = times[0]
    frames: list[LivenessFrame] = []
    for k, t_ms in zip(keys, times, strict=True):
        ref = new_ref("img")
        store.put(ref, slots[k].jpeg)
        frames.append(LivenessFrame(t_ms=t_ms - t0, image=ref))
    still_ref = new_ref("img")
    store.put(still_ref, still_image.data)

    capture = LivenessCapture(
        capture_id=new_capture_id(),
        session_nonce=nonce,
        challenge=challenge,
        still=still_ref,
        frames=frames,
        decode_fps=cfg.decode_fps,
        duration_ms=probe.duration_ms,
        width=width,
        height=height,
        flash=segments,
    )
    save_capture(store, capture)
    return capture
