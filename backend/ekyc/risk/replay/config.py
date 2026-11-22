"""The C1 placeholder for #12: which run to serve and the temporary T1 threshold.

`c1_aml.yaml` is read by the replay and the service layer only. It keeps the threshold out of
`policy/thresholds.yaml`, so `Decision.policy_version` does not change; the real T1 threshold
(the score at validation false-alarm rate 0.1%) is chosen in W5 and goes there.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from ekyc.checks.base import CheckFailure, check_result
from ekyc.contracts.check import CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.risk.aml.model import AmlModel, pinned
from ekyc.timing import Timer

C1_CONFIG = Path(__file__).with_name("c1_aml.yaml")
_RUN = re.compile(r"^[a-z0-9-]+/r[0-9]+$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class C1Config:
    run: str  # "<model id>/<run>", e.g. "aml-1/r02"
    model_sha256: str  # the pin: any other file is MODEL_HASH_MISMATCH
    threshold: (
        float | None
    )  # None opens no alert (T1 reads a missing threshold as none)


def load_c1(path: Path = C1_CONFIG) -> C1Config:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    run, sha, threshold = raw["run"], raw["model_sha256"], raw["threshold"]
    if not (isinstance(run, str) and _RUN.match(run)):
        raise ValueError(f"run is '<model id>/r<number>', not {run!r}")
    if not (isinstance(sha, str) and _SHA256.match(sha)):
        raise ValueError("model_sha256 is 64 lowercase hex digits")
    if threshold is not None and not (
        isinstance(threshold, float) and 0 < threshold < 1
    ):
        raise ValueError("threshold is a number between 0 and 1, or null")
    return C1Config(run, sha, threshold)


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
