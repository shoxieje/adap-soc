"""Package the frozen DOC-1 data and shared source for a visible-cell Colab run."""

import argparse
import json
from pathlib import Path

from ekyc.checks.document.type_bundle import (
    create_test_archive,
    create_training_archive,
)
from ekyc.io import write_once


def package(root: Path, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=False)
    repo = Path(__file__).resolve().parents[1]
    train = create_training_archive(root, repo, out / "document-type-v4-colab.zip")
    test = create_test_archive(root, out / "document-type-v4-test.sealed.zip")
    report = {
        "training": train,
        "independent_test": test,
        "training_started": False,
        "optimizer_steps": 0,
        "test_scored": False,
    }
    write_once(out / "checksums.json", json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    package(args.data_root, args.out)
