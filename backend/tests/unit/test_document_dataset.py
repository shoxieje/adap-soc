"""Dataset independence and the training/serving pixel contract; no external data."""

import pytest


def test_same_document_cannot_enter_training_and_test_via_different_captures() -> None:
    from ekyc.checks.document.type_dataset import audit_records

    rows = [
        {
            "path": "images/a.jpg",
            "sha256": "a" * 64,
            "label": "specimen_front",
            "split": "train",
            "group": "document-1",
            "portrait": "portrait-1",
            "family": "specimen",
            "source": "generated",
            "profile": "flat",
        },
        {
            "path": "images/b.jpg",
            "sha256": "b" * 64,
            "label": "specimen_front",
            "split": "test",
            "group": "document-1",
            "portrait": "portrait-1",
            "family": "specimen",
            "source": "generated",
            "profile": "tilted",
        },
    ]
    with pytest.raises(ValueError, match="document group crosses splits"):
        audit_records(rows)


def test_training_input_preserves_the_existing_server_pixel_transform() -> None:
    import numpy as np
    from PIL import Image

    from ekyc.checks.document.card_detect import detect_card
    from ekyc.checks.document.forgery_features import straighten
    from ekyc.checks.document.type_features import prepare_input

    image = Image.fromarray(
        np.random.default_rng(17).integers(0, 256, (540, 856, 3), dtype=np.uint8)
    )
    card = straighten(image, detect_card(image).quad).resize((320, 224))
    pixels = np.asarray(card, dtype=np.float32) / 255
    expected = (
        (pixels - np.array([0.485, 0.456, 0.406], dtype=np.float32))
        / np.array([0.229, 0.224, 0.225], dtype=np.float32)
    ).transpose(2, 0, 1)
    np.testing.assert_array_equal(prepare_input(image), expected)


@pytest.mark.parametrize("shared", ["portrait", "sha256"])
def test_portraits_and_image_bytes_do_not_leak_between_partitions(shared: str) -> None:
    from ekyc.checks.document.type_dataset import audit_records

    rows = [
        {
            "path": f"{part}.jpg",
            "sha256": char * 64,
            "label": "other_document",
            "split": part,
            "group": f"doc-{part}",
            "portrait": f"face-{part}",
            "family": "public",
            "source": "public",
            "profile": "flat",
        }
        for part, char in [("train", "a"), ("test", "b")]
    ]
    rows[1][shared] = rows[0][shared]
    with pytest.raises(ValueError, match="cross"):
        audit_records(rows)


def test_new_test_cannot_reuse_an_earlier_models_development_document() -> None:
    from ekyc.checks.document.type_dataset import audit_records

    row = {
        "path": "test.jpg",
        "sha256": "a" * 64,
        "label": "other_document",
        "split": "test",
        "group": "previously-used",
        "portrait": "",
        "family": "public",
        "source": "public",
        "profile": "flat",
    }
    with pytest.raises(ValueError, match="earlier DOC-1"):
        audit_records([row], prior_groups={"previously-used"})


def test_training_rejects_a_test_manifest_before_opening_any_image(
    tmp_path: object,
) -> None:
    import csv
    import hashlib
    import json
    from pathlib import Path

    from ekyc.checks.document.type_dataset import load_development

    root = Path(str(tmp_path))
    path = root / "development.csv"
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["path", "sha256", "label", "split", "group"]
        )
        writer.writeheader()
        writer.writerow(
            {
                "path": "unreadable.jpg",
                "sha256": "a" * 64,
                "label": "other_document",
                "split": "test",
                "group": "test-only",
            }
        )
    (root / "dataset.json").write_text(
        json.dumps(
            {
                "development_manifest_sha256": hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
            }
        )
    )
    with pytest.raises(ValueError, match="test records are forbidden"):
        load_development(path, root)


def test_colab_training_archive_has_no_test_images_or_application_secrets(
    tmp_path: object,
) -> None:
    import csv
    import hashlib
    import json
    import zipfile
    from pathlib import Path

    from PIL import Image

    from ekyc.checks.document.type_bundle import create_training_archive

    root = Path(str(tmp_path)) / "data"
    root.mkdir()
    rows = []
    for part in ("train", "val"):
        for i, label in enumerate(
            ("specimen_front", "specimen_back", "other_document")
        ):
            relative = f"images/{part}/{i}.png"
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new(
                "RGB", (64, 48), (i * 30, 50 if part == "train" else 100, 90)
            ).save(path)
            rows.append(
                {
                    "path": relative,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "label": label,
                    "split": part,
                    "group": f"{part}-{i}",
                    "portrait": "",
                    "family": "synthetic",
                    "source": "generated",
                    "profile": "flat",
                    "quality": "pass",
                }
            )
    manifest = root / "development.csv"
    with manifest.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (root / "dataset.json").write_text(
        json.dumps(
            {
                "version": "unit",
                "development_manifest_sha256": hashlib.sha256(
                    manifest.read_bytes()
                ).hexdigest(),
            }
        )
    )
    (root / "images/test").mkdir()
    (root / "images/test/never-read.png").write_bytes(b"sealed test")
    repo = Path(__file__).resolve().parents[3]
    archive = Path(str(tmp_path)) / "training.zip"
    create_training_archive(root, repo, archive)
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
    assert sum(name.startswith("data/images/") for name in names) == 6
    assert not any(
        "/test/" in name
        or name.endswith("test.csv")
        or ".env" in name
        or "/app/" in name
        for name in names
    )
