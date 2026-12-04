"""Verify development bytes and shared preprocessing; no inference or test reads."""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from ekyc.checks.document.type_dataset import load_development
from ekyc.checks.document.type_features import prepare_input
from ekyc.io import file_sha256


def verify(root: Path) -> dict[str, object]:
    if (root / "images/test").exists():
        raise ValueError(
            "independent test images must stay outside the training package"
        )
    train, val = load_development(root / "development.csv", root)
    cases = json.loads((root / "parity.json").read_text())
    maximum = 0.0
    with np.load(root / "parity.npz", allow_pickle=False) as expected:
        for case in cases:
            with Image.open(root / case["path"]) as image:
                actual = prepare_input(image)
            maximum = max(maximum, float(np.abs(actual - expected[case["key"]]).max()))
            np.testing.assert_allclose(actual, expected[case["key"]], rtol=0, atol=1e-5)
    return {
        "train": len(train),
        "val": len(val),
        "manifest_sha256": file_sha256(root / "development.csv"),
        "preprocessing_cases": len(cases),
        "preprocessing_max_abs_error": maximum,
        "test_images_present": (root / "images/test").exists(),
        "test_read": False,
        "optimizer_steps": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.data_root), indent=2))  # noqa: T201 -- preparation CLI
