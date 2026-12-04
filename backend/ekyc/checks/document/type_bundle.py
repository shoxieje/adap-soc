"""Explicit allow-list for the Colab package. Test data has a separate archive."""

import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from ekyc.checks.document.type_dataset import load_development
from ekyc.checks.document.type_features import prepare_input
from ekyc.io import file_sha256

MODULES = (
    "io.py",
    "checks/document/card_detect.py",
    "checks/document/forgery_features.py",
    "checks/document/type_dataset.py",
    "checks/document/type_features.py",
    "checks/document/train_type.py",
    "checks/document/verify_type_data.py",
)
REQUIREMENTS = "numpy==2.5.4\nPillow==13.0.0\nopencv-python-headless==5.1.0.95\nonnx==1.23.2\nsafetensors==0.8.0\nonnxruntime==1.32.0\n"
SOURCES = """# DOC-1 data sources

Own watermarked specimens and non-ID cards: course-project synthetic layouts;
never actual citizen identity documents. Capture changes are simulations.

- IDNet: Xie et al., IEEE BigData 2024; CC0-1.0. Synthetic IDs and portraits.
  https://zenodo.org/records/13854897 (EST, ALB; CA is held out).
- DLC-2021: Polevoy et al., Journal of Imaging 2022; CC-BY-SA-2.5.
  https://zenodo.org/records/6469588 . Derived data retain upstream terms.
- SIDTD: CVC synthetic identity document dataset; CC-BY-4.0.
  http://datasets.cvc.uab.es/SIDTD/ . Frozen provenance in forgery-split-v2.
- FantasyID: Korshunov et al., IJCB 2025; CC-BY-4.0 / CC0 components.
  https://zenodo.org/records/17063366 . Retain original component terms.
- Synthetic portraits: DeepFake-Faces-Stimuli, MIT, pinned revision
  28bd8dc650b0fa436205c93a7261855130f3009e.
  https://huggingface.co/datasets/LucaCorvitto/DeepFake-Faces-Stimuli

No raw images, model weights or credentials are stored in git. The training
package excludes the independent test images and labels. No model has scored
the new test. These data do not establish real CCCD or actual device accuracy.
"""


def create_training_archive(root: Path, repo: Path, out: Path) -> dict[str, Any]:
    train, val = load_development(root / "development.csv", root)
    source = repo / "backend" / "ekyc"
    arrays: dict[str, np.ndarray] = {}
    cases = []
    # Select known development examples only for preprocessing parity, never test.
    for index, rows in enumerate((train, val)):
        for label in ("specimen_front", "specimen_back", "other_document"):
            row = next(r for r in rows if r["label"] == label)
            key = f"case_{index}_{label}"
            with Image.open(root / row["path"]) as image:
                arrays[key] = prepare_input(image)
            cases.append({"key": key, "path": row["path"]})
    buffer = io.BytesIO()
    np.savez_compressed(buffer, allow_pickle=False, **arrays)
    with zipfile.ZipFile(
        out, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=1
    ) as archive:
        for relative in ("dataset.json", "development.csv"):
            archive.write(root / relative, f"data/{relative}")
        for row in [*train, *val]:
            archive.write(root / row["path"], f"data/{row['path']}")
        for package in ("ekyc", "ekyc/checks", "ekyc/checks/document"):
            archive.writestr(
                f"source/{package}/__init__.py",
                '"""Training namespace; application wiring is excluded."""\n',
            )
        hashes = {}
        for name in MODULES:
            path = source / name
            archive.write(path, f"source/ekyc/{name}")
            hashes[name] = file_sha256(path)
        archive.writestr(
            "source/source_manifest.json", json.dumps(hashes, indent=2) + "\n"
        )
        archive.writestr("data/parity.npz", buffer.getvalue())
        archive.writestr("data/parity.json", json.dumps(cases, indent=2) + "\n")
        archive.writestr("requirements-colab.txt", REQUIREMENTS)
        archive.writestr("SOURCES.md", SOURCES)
    return {
        "path": str(out),
        "sha256": file_sha256(out),
        "bytes": out.stat().st_size,
        "train": len(train),
        "val": len(val),
        "test_images": 0,
        "source_sha256": hashes,
    }


def create_test_archive(root: Path, out: Path) -> dict[str, Any]:
    lock = json.loads((root / "dataset.json").read_text())
    if file_sha256(root / "test.csv") != lock["test_manifest_sha256"]:
        raise ValueError("independent test manifest checksum mismatch")
    with (root / "test.csv").open() as f:
        rows = list(csv.DictReader(f))
    with zipfile.ZipFile(
        out, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=1
    ) as archive:
        archive.write(root / "dataset.json", "dataset.json")
        archive.write(root / "test.csv", "test.csv")
        for row in rows:
            path = (root / row["path"]).resolve()
            if (
                row["split"] != "test"
                or not path.is_relative_to(root.resolve())
                or file_sha256(path) != row["sha256"]
            ):
                raise ValueError("independent test asset mismatch")
            archive.write(path, row["path"])
        archive.writestr("SOURCES.md", SOURCES)
    return {
        "path": str(out),
        "sha256": file_sha256(out),
        "bytes": out.stat().st_size,
        "test_images": len(rows),
        "model_scoring_performed": False,
    }
