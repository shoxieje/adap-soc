"""The C1 placeholder for #12: reads the active `aml-1` entry from `ekyc/models.yaml`.

Keeping `c1_threshold` in the model registry instead of `policy/thresholds.yaml` ensures
`Decision.policy_version` stays untouched until the real validation threshold is frozen in W5.
"""

from dataclasses import dataclass
from pathlib import Path

from ekyc.checks.base import CheckFailure, check_result
from ekyc.contracts.check import CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.registry import MODELS_REGISTRY, active_model
from ekyc.risk.aml.model import MODEL_FILE, AmlModel, pinned
from ekyc.timing import Timer

C1_CONFIG = MODELS_REGISTRY


@dataclass(frozen=True)
class C1Config:
    run: str  # "<model id>/<run>", e.g. "aml-1/r02"
    model_sha256: str  # the pin: any other file is MODEL_HASH_MISMATCH
    threshold: (
        float | None
    )  # None opens no alert (T1 reads a missing threshold as none)


def load_c1(path: Path = C1_CONFIG) -> C1Config:
    entry = active_model("aml-1", path=path)
    return C1Config(entry.version, entry.files[MODEL_FILE], entry.c1_threshold)


def load_model(
    cfg: C1Config, weights_root: Path, check_cfg: CheckThreshold
) -> AmlModel | CheckResult:
    """The pinned model, or the `error` result T1 turns into a `CHECK_ERROR` alert."""
    t = Timer()
    try:
        return pinned(cfg.run, cfg.model_sha256, root=weights_root).get(t)
    except CheckFailure as unavailable:
        return check_result(
            "aml",
            check_cfg,
            t,
            status="error",
            score=None,
            reasons=[unavailable.code],
            evidence={},
            model_version="unavailable",
        )
