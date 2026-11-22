"""Model registry (`models.yaml`) and sealed-test guard (`require_active_for_test`)."""

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, field_validator

MODELS_REGISTRY = Path(__file__).with_name("models.yaml")
ModelStage = Literal["active", "candidate"]

_RUN = re.compile(r"^r[0-9]+$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class ModelEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model_id: str
    run: str
    filename: str
    sha256: str
    stage: ModelStage
    c1_threshold: float | None = None

    @field_validator("run")
    @classmethod
    def _valid_run(cls, v: str) -> str:
        if not _RUN.fullmatch(v):
            raise ValueError(f"run must match r<digits>, got {v!r}")
        return v

    @field_validator("sha256")
    @classmethod
    def _valid_sha256(cls, v: str) -> str:
        if not _SHA256.fullmatch(v):
            raise ValueError("sha256 must be 64 lowercase hex digits")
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
    """Guard sealed L1 test splits so only the registry's `active` run may be evaluated."""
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
