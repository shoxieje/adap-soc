"""Make a LivenessCapture folder from a clip or a folder of frames (D-035, the fake producer).

M1 builds #6 against these folders before the real upload exists; the real upload writes the
same layout. Inputs: synthetic frames, CelebA-Spoof images or team members' consented clips
(D-036). Output goes to data/generated/captures/<capture_id>/ (git-ignored):

    capture.json   the LivenessCapture
    still.jpg      the "look straight" image
    frames/        000000.jpg, 000001.jpg, ... at a fixed rate

Run from backend/ (needs the ekyc package and, for a clip, ffmpeg on PATH):

    uv run python ../data/make_capture.py clip.mp4 --challenge turn_left,turn_right
    uv run python ../data/make_capture.py frames_dir/ --challenge turn_right,turn_left
"""

import argparse
import shutil
import subprocess
import uuid
from pathlib import Path

from ekyc.contracts.liveness import LivenessCapture, LivenessFrame

OUT_ROOT = Path(__file__).resolve().parent / "generated" / "captures"
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "source", type=Path, help="a video file or a folder of frame images"
    )
    ap.add_argument(
        "--challenge", required=True, help="comma-separated steps, in order"
    )
    ap.add_argument("--fps", type=int, default=10, help="decode rate (default 10)")
    ap.add_argument("--still", type=Path, help="the still; default: the last frame")
    args = ap.parse_args()
    if not args.source.exists():
        raise SystemExit(f"not found: {args.source}")
    if args.fps <= 0:
        raise SystemExit("--fps must be positive")

    capture_id = uuid.uuid4().hex[:12]
    out = OUT_ROOT / capture_id
    frames_dir = out / "frames"
    frames_dir.mkdir(parents=True)

    if args.source.is_dir():
        images = sorted(
            p for p in args.source.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES
        )
        for i, img in enumerate(images):
            shutil.copy(img, frames_dir / f"{i:06d}{img.suffix.lower()}")
    else:
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-i",
                str(args.source),
                "-vf",
                f"fps={args.fps}",
                "-start_number",
                "0",
                "-q:v",
                "2",
                str(frames_dir / "%06d.jpg"),
            ],
            check=True,
        )

    frames = sorted(frames_dir.iterdir())
    if not frames:
        raise SystemExit(f"no frames found in {args.source}")
    still_src = args.still or frames[-1]
    shutil.copy(still_src, out / f"still{still_src.suffix.lower()}")

    capture = LivenessCapture(
        capture_id=capture_id,
        session_nonce=uuid.uuid4().hex,
        challenge=args.challenge.split(","),
        still=f"still{still_src.suffix.lower()}",
        frames=[
            LivenessFrame(t_ms=i * 1000 // args.fps, image=f"frames/{f.name}")
            for i, f in enumerate(frames)
        ],
    )
    (out / "capture.json").write_text(capture.model_dump_json(indent=2))
    print(f"{out}  ({len(frames)} frames)")  # noqa: T201 (CLI output)


if __name__ == "__main__":
    main()
