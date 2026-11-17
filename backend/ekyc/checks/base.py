"""The common check interface, the score-to-status rule, and the stub every check starts as."""

import time
from dataclasses import dataclass
from typing import Protocol

from ekyc.contracts.check import CheckInput, CheckResult, CheckStatus
from ekyc.contracts.thresholds import CheckThreshold


class Check(Protocol):
    """Every check #1-#12 implements this. Deterministic: same input, same result."""

    @property
    def name(self) -> str:
        """The CheckResult.check value, e.g. "face_match"."""
        ...

    @property
    def number(self) -> int:
        """1-12, as in architecture §4."""
        ...

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult: ...


def status_from_score(score: float, cfg: CheckThreshold) -> CheckStatus:
    """Map a raw score to a status with the check's direction, threshold, grey zone and hard threshold.

    hard_fail beats grey, grey beats pass/fail. At the threshold itself:
    higher_is_safer passes (score >= threshold), higher_is_riskier fails (score >= threshold).
    """
    if cfg.threshold is None:
        raise ValueError("threshold not set in thresholds.yaml")
    safer = cfg.direction == "higher_is_safer"
    if cfg.hard_threshold is not None:
        if (safer and score <= cfg.hard_threshold) or (
            not safer and score >= cfg.hard_threshold
        ):
            return "hard_fail"
    if cfg.grey_zone is not None:
        low, high = cfg.grey_zone
        if low <= score <= high:
            return "grey"
    passed = score >= cfg.threshold if safer else score < cfg.threshold
    return "pass" if passed else "fail"


@dataclass(frozen=True)
class StubCheck:
    """Placeholder until the owner swaps in the real check. Scores nothing, so it never passes.

    `error` is a non-pass status: the policy sends the case to review with CHECK_ERROR, and a
    run on stubs can never come out GREEN.
    """

    name: str
    number: int

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        start = time.perf_counter()
        return CheckResult(
            check=self.name,
            score=None,
            direction=cfg.direction,
            threshold=cfg.threshold,
            grey_zone=cfg.grey_zone,
            status="error",
            reasons=["STUB_NOT_IMPLEMENTED"],
            evidence={"stub": True, "subject_id": inp.subject_id},
            model_version="stub-0",
            latency_ms=int((time.perf_counter() - start) * 1000),
        )
