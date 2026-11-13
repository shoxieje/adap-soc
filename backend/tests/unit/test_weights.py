from pathlib import Path

import pytest

from ekyc.weights import weights_dir

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_defaults_to_data_weights_at_the_repo_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("WEIGHTS_DIR", raising=False)
    assert weights_dir() == REPO_ROOT / "data" / "weights"


def test_weights_dir_env_overrides_the_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("WEIGHTS_DIR", str(tmp_path))
    assert weights_dir() == tmp_path
