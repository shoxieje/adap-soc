"""Freeze `ibmaml-hismall-split v1` (data.md §6) from `data/raw/ibm-aml/HI-Small_Trans.csv`.

    uv run --directory backend python -m ekyc.risk.aml.split            # the per-day table only
    uv run --directory backend python -m ekyc.risk.aml.split --write    # also the manifest

Defaults: train = 1-6 Sep 2022, val = 7-8 Sep, test = 9-10 Sep, everything from 11 Sep on is
the dropped tail (data.md §7: read the per-day laundering share before freezing). The manifest
is `data/manifests/ibmaml-hismall-split-v1.json`: time ranges, counts and the source hash,
never rows. It is written once: `--write` refuses when the file is there, and a different
split is a new version in a new file.
"""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ekyc.risk.aml.data import MANIFEST, TIMESTAMP_FORMAT, load_hismall, make_split

SOURCE = MANIFEST.parents[1] / "raw" / "ibm-aml" / "HI-Small_Trans.csv"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def report(split: dict[str, Any]) -> str:
    """The per-day table and the part counts, for reading before freezing (data.md §7)."""
    lines = [f"{'day':<12}{'rows':>10}{'laundering':>12}{'share':>9}"]
    for d in split["per_day"]:
        share = d["laundering"] / d["rows"] if d["rows"] else 0.0
        lines.append(f"{d['day']:<12}{d['rows']:>10}{d['laundering']:>12}{share:>9.4%}")
    for part, c in split["parts"].items():
        lines.append(
            f"{part:<6} [{c['start']}, {c['end']}): "
            f"{c['rows']} rows, {c['laundering']} laundering"
        )
    t = split["dropped_tail"]
    lines.append(
        f"tail   from {t['from']}: {t['rows']} rows, {t['laundering']} laundering (dropped)"
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--train-end", default="2022-09-07", type=datetime.fromisoformat)
    p.add_argument("--val-end", default="2022-09-09", type=datetime.fromisoformat)
    p.add_argument("--end", default="2022-09-11", type=datetime.fromisoformat)
    p.add_argument("--write", action="store_true", help="write the manifest")
    args = p.parse_args(argv)
    if args.write and MANIFEST.exists():
        sys.stderr.write(f"{MANIFEST} is frozen: a different split is a new version\n")
        return 2
    if not SOURCE.is_file():
        sys.stderr.write(f"missing {SOURCE}: run data/download/ibm_aml.py first\n")
        return 2

    df = load_hismall(SOURCE)
    split = make_split(df, train_end=args.train_end, val_end=args.val_end, end=args.end)
    sys.stdout.write(report(split))
    if not args.write:
        return 0
    manifest = {
        "name": "ibmaml-hismall-split",
        "version": "v1",
        "source": {
            "file": SOURCE.name,
            "sha256": _sha256(SOURCE),
            "rows": int(len(df)),
        },
        "timestamp_format": TIMESTAMP_FORMAT,
        "txn_id": "0-based row index in the source file, as a string",
        **split,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    sys.stdout.write(f"wrote {MANIFEST}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
