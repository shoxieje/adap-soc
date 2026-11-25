"""Unit tests for the model registry, sealed-test guard, shared I/O helpers, and HKDF."""

from pathlib import Path

import pytest

from ekyc.checks.pinned import PinnedModel
from ekyc.io import file_sha256, write_once
from ekyc.registry import (
    active_model,
    load_registry,
    read_sealed,
    require_active_for_test,
)
from ekyc.storage._kdf import derive_key
from ekyc.storage.fields import id_number_hash
from ekyc.timing import Timer

_SYNTHETIC_REGISTRY = """\
aml-1:
  run: r02
  stage: active
  files:
    model.json: {sha}
  c1_threshold: 0.5829714536666871
CAND-1:
  run: r01
  stage: candidate
  files:
    model.onnx: {sha}
"""


def test_registry_loads_active_models_and_rejects_candidate(tmp_path: Path) -> None:
    reg = load_registry()
    assert {
        "aml-1",
        "FRG-1",
        "insightface",
        "minifasnet",
        "LIVE-1",
        "communityforensics",
        "ocr-1",
    } <= set(reg)
    aml = active_model("aml-1")
    assert aml.run == "r02" and aml.stage == "active"
    assert aml.c1_threshold is not None and 0 < aml.c1_threshold < 1
    assert active_model("FRG-1").version == "FRG-1/r03"
    assert active_model("ocr-1").version == "ocr-1/ppocrv3-viesvtr-v7"

    cand_reg = tmp_path / "models.yaml"
    cand_reg.write_text(_SYNTHETIC_REGISTRY.format(sha="a" * 64), encoding="utf-8")
    with pytest.raises(ValueError, match="candidate"):
        active_model("CAND-1", path=cand_reg)


def test_require_active_for_test_guards_sealed_splits(tmp_path: Path) -> None:
    reg_path = tmp_path / "models.yaml"
    reg_path.write_text(_SYNTHETIC_REGISTRY.format(sha="a" * 64), encoding="utf-8")

    entry = require_active_for_test("aml-1", "r02", path=reg_path)
    assert entry.version == "aml-1/r02"
    with pytest.raises(ValueError, match="sealed test splits"):
        require_active_for_test("CAND-1", "r01", path=reg_path)
    with pytest.raises(ValueError, match="active run for aml-1"):
        require_active_for_test("aml-1", "r01", path=reg_path)
    with pytest.raises(ValueError, match="unknown model"):
        require_active_for_test("missing-model", "r01", path=reg_path)


def test_a_sealed_result_is_read_only_for_the_active_run_and_every_read_is_logged(
    tmp_path: Path,
) -> None:
    reg_path = tmp_path / "models.yaml"
    reg_path.write_text(_SYNTHETIC_REGISTRY.format(sha="a" * 64), encoding="utf-8")
    sealed = tmp_path / "test.sealed.json"
    sealed.write_text('{"recall": 0.5}')
    log = tmp_path / "test-reads.md"
    log.write_text("| Date | Run | File | File SHA-256 |\n")

    assert read_sealed("aml-1", "r02", sealed, path=reg_path, log=log) == {
        "recall": 0.5
    }
    with pytest.raises(ValueError, match="active run"):
        read_sealed("aml-1", "r01", sealed, path=reg_path, log=log)
    with pytest.raises(ValueError, match="sealed test splits"):
        read_sealed("CAND-1", "r01", sealed, path=reg_path, log=log)

    rows = log.read_text().splitlines()[1:]
    assert len(rows) == 1 and "aml-1/r02" in rows[0] and file_sha256(sealed) in rows[0]


def test_every_check_model_is_pinned_in_the_registry() -> None:
    from ekyc.checks.document.forgery import FRG_MODEL
    from ekyc.checks.document.ocr import OCR_DET_MODEL, OCR_REC_MODEL
    from ekyc.checks.person.deepfake import COMMUNITY_FORENSICS
    from ekyc.checks.person.faces import DETECTOR, EMBEDDER
    from ekyc.checks.person.spoof import MINIFASNET

    reg = load_registry()
    for m in (
        COMMUNITY_FORENSICS,
        DETECTOR,
        EMBEDDER,
        FRG_MODEL,
        MINIFASNET,
        OCR_DET_MODEL,
        OCR_REC_MODEL,
    ):
        assert reg[m.model_id].run == m.run
        assert reg[m.model_id].files[m.filename] == m.sha256


def test_pinned_model_from_registry_loads_verified_weights(tmp_path: Path) -> None:
    target = tmp_path / "aml-1" / "r02" / "model.json"
    content = b'{"ok": true}\n'
    write_once(target, content)
    sha = file_sha256(target)

    reg_path = tmp_path / "models.yaml"
    write_once(
        reg_path,
        f"aml-1:\n  run: r02\n  stage: active\n  files:\n    model.json: {sha}\n",
    )

    pinned = PinnedModel.from_registry(
        "aml-1", lambda p: p.read_text(encoding="utf-8"), path=reg_path, root=tmp_path
    )
    assert pinned.get(Timer()) == '{"ok": true}\n'
    with pytest.raises(FileExistsError, match="frozen"):
        write_once(target, content)


def test_hkdf_subkeys_are_domain_separated() -> None:
    assert derive_key("secret", "image-store") != derive_key("secret", "card-field")
    assert derive_key("secret", "card-field") != derive_key("secret", "id-number")
    assert id_number_hash("secret", "079203001234") == id_number_hash(
        "secret", "0792 0300 1234"
    )
    with pytest.raises(ValueError, match="empty"):
        derive_key("", "image-store")
