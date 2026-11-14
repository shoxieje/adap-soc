"""Put a capture into the image store without the wizard: the producer M1 builds checks against.

The app's upload routes and this script call the same ingest (`ekyc.capture`), so a capture
made here is exactly what the wizard produces. Inputs: synthetic cards, CelebA-Spoof images or
team members' consented clips (D-036). It prints the capture's JSON; a check loads it with
`ekyc.storage.captures.load_card()` / `load_liveness()` and reads images with
`open_store().get(ref)`.

Run from backend/ with the store settings from .env (IMAGE_STORE_KEY, optional IMAGE_STORE_DIR):

    uv run --env-file ../.env python ../data/make_capture.py card front.jpg --side front
    uv run --env-file ../.env python ../data/make_capture.py clip clip.webm \\
        --challenge turn_left,look_up,turn_right,straight [--still still.jpg]
    uv run --env-file ../.env python ../data/make_capture.py frames frames_dir/ \\
        --challenge turn_right,turn_left,straight [--fps 10] [--still still.jpg]

`clip` goes through every check of the real upload (container, codec, cap, gaps). `frames` is
for image sets that were never a video (e.g. CelebA-Spoof): the frames are stored as given, at
`--fps` spacing, with no clip checks.
"""

import argparse
import io
from pathlib import Path

import av

from ekyc.capture.card import ingest_card
from ekyc.capture.images import check_image
from ekyc.capture.liveness import ingest_clip, upright
from ekyc.capture.rejection import CaptureRejected
from ekyc.contracts.capture import CardCapture
from ekyc.contracts.liveness import LivenessCapture, LivenessFrame
from ekyc.policy.thresholds import load_thresholds
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, new_ref, open_store

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def _last_frame_jpeg(clip: Path) -> bytes:
    with av.open(str(clip), mode="r") as container:
        last = None
        for frame in container.decode(video=0):
            last = frame
    if last is None:
        raise SystemExit(f"no frames in {clip}")
    out = io.BytesIO()
    upright(last).save(out, "JPEG", quality=95)
    return out.getvalue()


def _frames(store: ImageStore, args: argparse.Namespace) -> LivenessCapture:
    paths = sorted(
        p for p in args.source.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES
    )
    if not paths:
        raise SystemExit(f"no images in {args.source}")
    images = [check_image(p.read_bytes(), min_short_side=1) for p in paths]
    width, height = images[0].width, images[0].height
    frames = []
    for i, image in enumerate(images):
        ref = new_ref("img")
        store.put(ref, image.data)
        frames.append(LivenessFrame(t_ms=i * 1000 // args.fps, image=ref))
    still = check_image(
        args.still.read_bytes() if args.still else images[-1].data, min_short_side=1
    )
    still_ref = new_ref("img")
    store.put(still_ref, still.data)
    capture = LivenessCapture(
        capture_id=new_capture_id(),
        session_nonce=f"offline-{new_capture_id()}",
        challenge=args.challenge.split(","),
        still=still_ref,
        frames=frames,
        decode_fps=args.fps,
        duration_ms=len(frames) * 1000 // args.fps,
        width=width,
        height=height,
    )
    save_capture(store, capture)
    return capture


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="kind", required=True)
    card = sub.add_parser("card", help="one side of a card (an image file)")
    card.add_argument("source", type=Path)
    card.add_argument("--side", choices=["front", "back"], required=True)
    clip = sub.add_parser("clip", help="a recorded liveness clip (WebM or MP4)")
    clip.add_argument("source", type=Path)
    clip.add_argument("--challenge", required=True, help="comma-separated, in order")
    clip.add_argument("--still", type=Path, help="default: the clip's last frame")
    frames = sub.add_parser("frames", help="a folder of frame images")
    frames.add_argument("source", type=Path)
    frames.add_argument("--challenge", required=True, help="comma-separated, in order")
    frames.add_argument("--fps", type=int, default=10)
    frames.add_argument("--still", type=Path, help="default: the last frame")
    args = ap.parse_args()
    if not args.source.exists():
        raise SystemExit(f"not found: {args.source}")

    store = open_store()
    result: CardCapture | LivenessCapture
    try:
        if args.kind == "card":
            result = ingest_card(store, args.source.read_bytes(), args.side)
        elif args.kind == "clip":
            still = (
                args.still.read_bytes() if args.still else _last_frame_jpeg(args.source)
            )
            result = ingest_clip(
                store,
                args.source.read_bytes(),
                still,
                nonce=f"offline-{new_capture_id()}",
                challenge=args.challenge.split(","),
                cfg=load_thresholds().liveness_clip,
            )
        else:
            if args.fps <= 0:
                raise SystemExit("--fps must be positive")
            result = _frames(store, args)
    except CaptureRejected as e:
        raise SystemExit(f"rejected: {e}")
    print(result.model_dump_json(indent=2))  # noqa: T201 (CLI output)


if __name__ == "__main__":
    main()
