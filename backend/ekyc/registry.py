"""The model registry (`models.yaml`) and the one way to read a sealed test result.

`active_model` gives a model's served run; `PinnedModel.from_registry` loads its files by hash.
`read_sealed` opens a `*.sealed.json` test result only for the active run, and appends every
read to `docs/logs/test-reads.md`, so a second read for a model shows in review (D-038 (1)).

    uv run python -m ekyc.registry read-test aml-1 r02 path/to/test.sealed.json
"""

import json
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ekyc.io import file_sha256

MODELS_REGISTRY = Path(__file__).with_name("models.yaml")
TEST_READS = Path(__file__).resolve().parents[2] / "docs" / "logs" / "test-reads.md"
ModelStage = Literal["active", "candidate"]

_RUN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")  # a folder name: r02, v2, buffalo_l
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class ModelEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model_id: str
    run: str
    stage: ModelStage
    files: dict[str, str]  # file name -> SHA-256
    candidates: dict[str, dict[str, str]] = Field(default_factory=dict)
    c1_threshold: float | None = None

    @field_validator("run")
    @classmethod
    def _valid_run(cls, v: str) -> str:
        if not _RUN.fullmatch(v):
            raise ValueError(f"run must be a folder name, got {v!r}")
        return v

    @field_validator("files")
    @classmethod
    def _valid_files(cls, v: dict[str, str]) -> dict[str, str]:
        if not v:
            raise ValueError("a model pins at least one file")
        if any(
            not name or name in {".", ".."} or "/" in name or "\\" in name for name in v
        ):
            raise ValueError("each artifact file name must stay inside its run")
        if not all(_SHA256.fullmatch(sha) for sha in v.values()):
            raise ValueError("each sha256 is 64 lowercase hex digits")
        return v

    @model_validator(mode="after")
    def _distinct_candidates(self) -> ModelEntry:
        if self.run in self.candidates:
            raise ValueError("the current run cannot also be a candidate")
        return self

    @field_validator("candidates")
    @classmethod
    def _valid_candidates(
        cls, v: dict[str, dict[str, str]]
    ) -> dict[str, dict[str, str]]:
        for run, files in v.items():
            cls._valid_run(run)
            cls._valid_files(files)
        return v

    @field_validator("c1_threshold")
    @classmethod
    def _valid_threshold(cls, v: float | None) -> float | None:
        if v is not None and not (0.0 < v < 1.0):
            raise ValueError(f"c1_threshold must be in (0, 1) or null, got {v!r}")
        return v

    @property
    def version(self) -> str:
        return f"{self.model_id}/{self.run}"


def load_registry(path: Path = MODELS_REGISTRY) -> dict[str, ModelEntry]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"{path} must map model_id to entry metadata")
    entries: dict[str, ModelEntry] = {}
    for model_id, fields in raw.items():
        if not isinstance(fields, dict):
            raise ValueError(f"{model_id!r} entry must be a mapping")
        entries[str(model_id)] = ModelEntry(model_id=str(model_id), **fields)
    return entries


def active_model(model_id: str, *, path: Path = MODELS_REGISTRY) -> ModelEntry:
    entries = load_registry(path)
    if model_id not in entries:
        raise KeyError(model_id)
    entry = entries[model_id]
    if entry.stage != "active":
        raise ValueError(f"{model_id} ({entry.run}) is {entry.stage!r}, not 'active'")
    return entry


def require_active_for_test(
    model_id: str, run: str, *, path: Path = MODELS_REGISTRY
) -> ModelEntry:
    """The entry, if `run` is the active run of `model_id`; else the refusal."""
    entries = load_registry(path)
    if model_id not in entries:
        raise ValueError(f"unknown model {model_id!r} in {path}")
    entry = entries[model_id]
    if entry.stage != "active":
        raise ValueError(
            f"{model_id}/{entry.run} has stage={entry.stage!r}; sealed test splits "
            "require stage='active'"
        )
    if entry.run != run:
        raise ValueError(f"active run for {model_id} is {entry.run!r}, not {run!r}")
    return entry


def read_sealed(
    model_id: str,
    run: str,
    sealed: Path,
    *,
    path: Path = MODELS_REGISTRY,
    log: Path = TEST_READS,
) -> Any:
    """The test result in `sealed`, read for the active run only; the read is logged first."""
    entry = require_active_for_test(model_id, run, path=path)
    row = f"| {date.today().isoformat()} | {entry.version} | `{sealed.name}` | {file_sha256(sealed)} |\n"
    with log.open("a", encoding="utf-8") as f:
        f.write(row)
    return json.loads(sealed.read_text(encoding="utf-8"))


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "read-test":
        sys.exit(
            "usage: python -m ekyc.registry read-test <model id> <run> <sealed file>"
        )
    result = read_sealed(sys.argv[2], sys.argv[3], Path(sys.argv[4]))
    sys.stdout.write(json.dumps(result, indent=2) + "\n")
