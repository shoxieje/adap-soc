"""A frozen DOC-1 release is verified before it is registered or copied."""

import json
import zipfile
from pathlib import Path

import numpy as np
import pytest

from ekyc.checks.document import type_features
from ekyc.checks.document.type_release import verify_release
from ekyc.io import file_sha256, write_once


@pytest.fixture
def release_dir(
    tmp_path: Path,
) -> Path:
    manifest = {
        "classes": ["specimen_front", "specimen_back", "other_document"],
        "temperature": 0.5,
        "threshold": 0.9,
        "test_read": False,
        "val": 20,
        "val_confident": 18,
        "val_confident_errors": 0,
        "confidence_rule_satisfied": True,
        "model_sha256": "",
        "best_epoch": 2,
        "feature_sha256": file_sha256(Path(type_features.__file__)),
    }
    write_once(tmp_path / "model.onnx", b"synthetic artifact, never loaded")
    for name in [
        "model.safetensors",
        "run.json",
        "history.jsonl",
        "validation.npz",
        "run-plan.json",
        "source.zip",
        "model-card.md",
    ]:
        write_once(tmp_path / name, b"synthetic evidence, never loaded")
    labels = np.array([0] * 6 + [1] * 6 + [2] * 6 + [0, 0])
    probabilities = np.full((20, 3), 0.025)
    probabilities[np.arange(20), labels] = 0.95
    probabilities[-2:] = [0.5, 0.3, 0.2]
    np.savez_compressed(
        tmp_path / "validation.npz",
        probabilities=probabilities,
        labels=labels,
        groups=np.array([f"synthetic-group-{i}" for i in range(20)]),
        sources=np.array(["synthetic"] * 20),
    )
    with zipfile.ZipFile(tmp_path / "source.zip", "w") as source:
        for name in [
            "type_features.py",
            "type_dataset.py",
            "card_detect.py",
            "forgery_features.py",
        ]:
            source.write(
                Path(type_features.__file__).with_name(name),
                f"source/ekyc/checks/document/{name}",
            )
    provenance = {
        "trainer_sha256": "c" * 64,
        "package_sha256": "d" * 64,
        "development_manifest_sha256": "e" * 64,
        "test_read": False,
    }
    plan = {
        "trainer_sha256": "c" * 64,
        "package_sha256": "d" * 64,
        "development_manifest_sha256": "e" * 64,
        "epochs": 2,
    }
    (tmp_path / "run.json").write_text(json.dumps(provenance))
    (tmp_path / "run-plan.json").write_text(json.dumps(plan))
    manifest.update(
        {
            "provenance": provenance,
            "manifest_sha256": "e" * 64,
            "safetensors_sha256": file_sha256(tmp_path / "model.safetensors"),
            "epochs": 2,
            "optimizer_steps": 4,
            "history": [{"epoch": 1, "val_loss": 0.2}, {"epoch": 2, "val_loss": 0.1}],
        }
    )
    manifest["model_sha256"] = file_sha256(tmp_path / "model.onnx")
    write_once(tmp_path / "manifest.json", json.dumps(manifest))
    write_once(
        tmp_path / "validation-verification.json",
        json.dumps(
            {
                "test_read": False,
                "run": "DOC-1/r03",
                "split": "val",
                "temperature": 0.5,
                "threshold": 0.9,
                "best_epoch": 2,
                "count": 20,
                "parity": {
                    "validation_rows": 20,
                    "argmax_mismatches": 0,
                    "confidence_routing_mismatches": 0,
                    "onnx_vs_saved_validation_max_abs": 0.000001,
                    "cpu_torch_cases": 12,
                    "cpu_torch_vs_onnx_max_abs": 0.000001,
                    "best_checkpoint_state_identical": True,
                },
            }
        ),
    )
    files = {
        name: file_sha256(tmp_path / name)
        for name in [
            "model.onnx",
            "model.safetensors",
            "manifest.json",
            "run.json",
            "history.jsonl",
            "validation.npz",
            "validation-verification.json",
            "run-plan.json",
            "source.zip",
            "model-card.md",
        ]
    }
    write_once(
        tmp_path / "freeze.json",
        json.dumps(
            {
                "run": "DOC-1/r03",
                "schema_version": 1,
                "classes": manifest["classes"],
                "temperature": 0.5,
                "threshold": 0.9,
                "best_epoch": 2,
                "confidence_rule_satisfied": True,
                "independent_test_read": False,
                "model_sha256": manifest["model_sha256"],
                "files": files,
                "run_plan_sha256": file_sha256(tmp_path / "run-plan.json"),
            }
        ),
    )
    return tmp_path


def reseal(directory: Path) -> str:
    path = directory / "freeze.json"
    freeze = json.loads(path.read_text())
    freeze["files"] = {name: file_sha256(directory / name) for name in freeze["files"]}
    path.write_text(json.dumps(freeze))
    return file_sha256(path)


def test_release_checks_every_file_against_the_externally_pinned_freeze(
    release_dir: Path,
) -> None:
    release = verify_release(
        release_dir, freeze_sha256=file_sha256(release_dir / "freeze.json")
    )
    assert release.run == "DOC-1/r03"
    assert release.threshold == 0.9
    assert release.files["model.onnx"] == file_sha256(release_dir / "model.onnx")


def test_a_release_requires_source_and_training_provenance(release_dir: Path) -> None:
    path = release_dir / "freeze.json"
    freeze = json.loads(path.read_text())
    del freeze["files"]["source.zip"]
    path.write_text(json.dumps(freeze))
    with pytest.raises(ValueError, match="incomplete"):
        verify_release(release_dir, freeze_sha256=file_sha256(path))


def test_release_rejects_a_different_training_recipe_even_if_rehashed(
    release_dir: Path,
) -> None:
    path = release_dir / "run-plan.json"
    plan = json.loads(path.read_text())
    plan["trainer_sha256"] = "f" * 64
    path.write_text(json.dumps(plan))
    with pytest.raises(ValueError, match="provenance|recipe"):
        verify_release(release_dir, freeze_sha256=reseal(release_dir))


def test_release_rejects_validation_from_another_operating_point(
    release_dir: Path,
) -> None:
    path = release_dir / "validation-verification.json"
    validation = json.loads(path.read_text())
    validation["threshold"] = 0.8
    path.write_text(json.dumps(validation))
    with pytest.raises(ValueError, match="calibration"):
        verify_release(release_dir, freeze_sha256=reseal(release_dir))


@pytest.mark.parametrize(
    "filename",
    [
        "model.onnx",
        "model.safetensors",
        "manifest.json",
        "run.json",
        "history.jsonl",
        "validation.npz",
        "validation-verification.json",
        "run-plan.json",
        "source.zip",
        "model-card.md",
    ],
)
def test_changed_release_artifacts_are_rejected(
    release_dir: Path, filename: str
) -> None:
    (release_dir / filename).write_bytes(b"changed after freeze")
    with pytest.raises(ValueError, match="checksum"):
        verify_release(
            release_dir, freeze_sha256=file_sha256(release_dir / "freeze.json")
        )


def test_changed_freeze_is_rejected_against_the_recorded_pin(release_dir: Path) -> None:
    pinned = file_sha256(release_dir / "freeze.json")
    path = release_dir / "freeze.json"
    path.write_text(path.read_text() + "\n")
    with pytest.raises(ValueError, match="freeze checksum"):
        verify_release(release_dir, freeze_sha256=pinned)


@pytest.mark.parametrize(
    "key,value",
    [
        ("argmax_mismatches", 1),
        ("confidence_routing_mismatches", 1),
        ("onnx_vs_saved_validation_max_abs", 0.001),
        ("cpu_torch_vs_onnx_max_abs", float("nan")),
        ("validation_rows", 19),
        ("best_checkpoint_state_identical", False),
    ],
)
def test_failed_export_evidence_cannot_be_released(
    release_dir: Path, key: str, value: object
) -> None:
    path = release_dir / "validation-verification.json"
    validation = json.loads(path.read_text())
    validation["parity"][key] = value
    path.write_text(json.dumps(validation))
    with pytest.raises(ValueError, match="parity"):
        verify_release(release_dir, freeze_sha256=reseal(release_dir))


@pytest.mark.parametrize(
    "key,value",
    [
        ("val_confident_errors", 1),
        ("val_confident", 0),
        ("confidence_rule_satisfied", False),
    ],
)
def test_failed_confidence_rule_cannot_be_released(
    release_dir: Path, key: str, value: object
) -> None:
    path = release_dir / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest[key] = value
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="confidence rule"):
        verify_release(release_dir, freeze_sha256=reseal(release_dir))


def test_test_exposure_cannot_be_hidden_in_a_development_release(
    release_dir: Path,
) -> None:
    path = release_dir / "validation-verification.json"
    validation = json.loads(path.read_text())
    validation["test_read"] = True
    path.write_text(json.dumps(validation))
    with pytest.raises(ValueError, match="independent test"):
        verify_release(release_dir, freeze_sha256=reseal(release_dir))


def test_release_rejects_different_serving_preprocessing(release_dir: Path) -> None:
    path = release_dir / "manifest.json"
    manifest = json.loads(path.read_text())
    manifest["feature_sha256"] = "f" * 64
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="preprocessing"):
        verify_release(release_dir, freeze_sha256=reseal(release_dir))


def test_release_checks_crop_and_straightening_source_too(release_dir: Path) -> None:
    path = release_dir / "source.zip"
    with zipfile.ZipFile(path) as source:
        contents = {name: source.read(name) for name in source.namelist()}
    contents["source/ekyc/checks/document/card_detect.py"] = b"different crop detector"
    with zipfile.ZipFile(path, "w") as target:
        for name, content in contents.items():
            target.writestr(name, content)
    with pytest.raises(ValueError, match="preprocessing"):
        verify_release(release_dir, freeze_sha256=reseal(release_dir))


def test_release_recomputes_confident_errors_from_the_raw_validation_arrays(
    release_dir: Path,
) -> None:
    path = release_dir / "validation.npz"
    with np.load(path, allow_pickle=False) as archive:
        data = {name: archive[name].copy() for name in archive.files}
    data["probabilities"][6] = [
        0.99,
        0.005,
        0.005,
    ]  # A back confidently called a front.
    np.savez_compressed(path, **data)
    with pytest.raises(ValueError, match="validation arrays"):
        verify_release(release_dir, freeze_sha256=reseal(release_dir))


def test_verified_archive_installs_without_overwriting_and_can_be_retried(
    release_dir: Path,
    tmp_path: Path,
) -> None:
    from ekyc.checks.document.type_release import install_release

    bundle = tmp_path / "release.zip"
    with zipfile.ZipFile(bundle, "w") as archive:
        freeze = json.loads((release_dir / "freeze.json").read_text())
        for name in [*freeze["files"], "freeze.json"]:
            archive.write(release_dir / name, name)
    root = tmp_path / "weights"
    expected = file_sha256(release_dir / "freeze.json")
    installed = install_release(
        bundle, root, archive_sha256=file_sha256(bundle), freeze_sha256=expected
    )
    destination = root / "DOC-1/r03"
    assert installed.run == "DOC-1/r03"
    assert (
        destination / "model.onnx"
    ).read_bytes() == b"synthetic artifact, never loaded"
    assert (destination / "model.onnx").stat().st_mode & 0o222 == 0
    assert (
        install_release(
            bundle, root, archive_sha256=file_sha256(bundle), freeze_sha256=expected
        )
        == installed
    )


def test_installer_rejects_paths_outside_the_release_before_publication(
    release_dir: Path,
    tmp_path: Path,
) -> None:
    from ekyc.checks.document.type_release import install_release

    bundle = tmp_path / "unsafe.zip"
    freeze = json.loads((release_dir / "freeze.json").read_text())
    with zipfile.ZipFile(bundle, "w") as archive:
        for name in [*freeze["files"], "freeze.json"]:
            archive.write(release_dir / name, name)
        archive.writestr("../escaped.txt", b"must never be extracted")
    root = tmp_path / "weights"
    with pytest.raises(ValueError, match="unsafe"):
        install_release(
            bundle,
            root,
            archive_sha256=file_sha256(bundle),
            freeze_sha256=file_sha256(release_dir / "freeze.json"),
        )
    assert not (tmp_path / "escaped.txt").exists()
    assert not (root / "DOC-1/r03").exists()


def test_training_data_cannot_be_added_to_a_model_release(release_dir: Path) -> None:
    training = release_dir / "training.csv"
    training.write_text("synthetic training data must stay separate\n")
    path = release_dir / "freeze.json"
    freeze = json.loads(path.read_text())
    freeze["files"]["training.csv"] = file_sha256(training)
    path.write_text(json.dumps(freeze))
    with pytest.raises(ValueError, match="unexpected"):
        verify_release(release_dir, freeze_sha256=file_sha256(path))
