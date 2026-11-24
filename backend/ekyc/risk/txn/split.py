"""Freeze `paysim-split v1` (data.md §6) from `data/raw/paysim/PS_...log.csv`.

    uv run --directory backend python -m ekyc.risk.txn.split            # the part sizes only
    uv run --directory backend python -m ekyc.risk.txn.split --write    # also the manifest

Train = the first 70% of the steps, val = the next 15%, test = the rest. The manifest holds
step ranges, row and fraud counts and the source hash, never rows; it is written once: `--write`
refuses when the file is there, and a different split is a new version in a new file. What is
printed has the rows of every part and the fraud count of train and val only: the test part's
label count goes to the manifest and nowhere else.
"""

import argparse
import json
import sys
from datetime import UTC, datetime

from ekyc.io import file_sha256, write_once
from ekyc.risk.txn.data import (
    MANIFEST,
    SOURCE,
    default_boundaries,
    load_paysim,
    make_split,
)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--train-end", type=int, help="first step of val (default: 70%%)")
    p.add_argument("--val-end", type=int, help="first step of test (default: 85%%)")
    p.add_argument("--write", action="store_true", help="write the manifest")
    args = p.parse_args(argv)
    if args.write and MANIFEST.exists():
        sys.stderr.write(f"{MANIFEST} is frozen: a different split is a new version\n")
        return 2
    if not SOURCE.is_file():
        sys.stderr.write(f"missing {SOURCE}: download Kaggle ealaxi/paysim1 first\n")
        return 2

    df = load_paysim(SOURCE)
    train_end, val_end = default_boundaries(int(df["step"].max()))
    split = make_split(
        df,
        train_end=train_end if args.train_end is None else args.train_end,
        val_end=val_end if args.val_end is None else args.val_end,
    )
    for part, c in split["parts"].items():
        fraud = "" if part == "test" else f", {c['fraud']} fraud"
        sys.stdout.write(
            f"{part:<6} steps [{c['start_step']}, {c['end_step']}): {c['rows']} rows{fraud}\n"
        )
    if not args.write:
        return 0
    manifest = {
        "name": "paysim-split",
        "version": "v1",
        "source": {
            "file": SOURCE.name,
            "sha256": file_sha256(SOURCE),
            "rows": int(len(df)),
        },
        "step": "one hour of the simulation; a part is the steps in [start_step, end_step)",
        "never_read": [
            "oldbalanceOrg",
            "newbalanceOrig",
            "oldbalanceDest",
            "newbalanceDest",
            "isFlaggedFraud",
        ],
        **split,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    write_once(MANIFEST, json.dumps(manifest, indent=2) + "\n")
    sys.stdout.write(f"wrote {MANIFEST}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
