"""The common check interface, the score-to-status rule, the shared result builder, the base
for scored checks, and the stub every check starts as."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Protocol

from ekyc.contracts.check import CheckInput, CheckResult, CheckStatus
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.timing import Timer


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


class ScoreOutOfRange(ValueError):
    """A check produced a score outside [0, 1]: a bug in its mapping (e.g. a raw cosine)."""


@dataclass(frozen=True)
class Score:
    """What a scored check computes: a value in [0, 1], its reason codes and its evidence.

    Evidence holds references and small typed values, never raw images (CheckResult contract).
    """

    value: float
    reasons: list[str] = field(default_factory=list)
    evidence: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not 0.0 <= self.value <= 1.0:  # NaN fails this too
            raise ScoreOutOfRange(f"score must be in [0, 1], got {self.value}")


class CheckFailure(Exception):
    """The check could not score its input: an `error` result, never a pass.

    `code` becomes the result's reason, e.g. IMAGE_UNREADABLE, CARD_NOT_FOUND, NO_FACE,
    MODEL_UNAVAILABLE.
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def check_result(
    name: str,
    cfg: CheckThreshold,
    t: Timer,
    *,
    status: CheckStatus,
    score: float | None,
    reasons: list[str],
    evidence: dict[str, Any],
    model_version: str,
) -> CheckResult:
    """The one place a CheckResult is assembled: thresholds copied from `cfg`, time from `t`."""
    return CheckResult(
        check=name,
        score=score,
        direction=cfg.direction,
        threshold=cfg.threshold,
        grey_zone=cfg.grey_zone,
        status=status,
        reasons=reasons,
        evidence=evidence,
        model_version=model_version,
        latency_ms=t.total_ms,
        timings_ms=t.stages_ms,
    )


class ScoredCheck(ABC):
    """A check with a score in [0, 1]: implement `_score`, the rest is shared.

    The status comes from `status_from_score` and the thresholds in `cfg`. A `CheckFailure`
    raised by `_score` becomes an `error` result with its code as the reason; a score outside
    [0, 1] becomes `error` with SCORE_OUT_OF_RANGE. A score from a model with another range is
    mapped by the check (ArcFace cosine in [-1, 1] is clamped at 0). Until its threshold is
    tuned (`null` in thresholds.yaml) a check reports its score with status `error` and
    THRESHOLD_NOT_SET: scored, but never a pass.
    """

    name: str
    number: int
    model_version: str

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        t = Timer()
        try:
            s = self._score(inp, t)
        except (CheckFailure, ScoreOutOfRange) as e:
            code = e.code if isinstance(e, CheckFailure) else "SCORE_OUT_OF_RANGE"
            return check_result(
                self.name,
                cfg,
                t,
                status="error",
                score=None,
                reasons=[code],
                evidence={},
                model_version=self.model_version,
            )
        untuned = cfg.threshold is None
        return check_result(
            self.name,
            cfg,
            t,
            status="error" if untuned else status_from_score(s.value, cfg),
            score=s.value,
            reasons=[*s.reasons, "THRESHOLD_NOT_SET"] if untuned else s.reasons,
            evidence=s.evidence,
            model_version=self.model_version,
        )

    @abstractmethod
    def _score(self, inp: CheckInput, t: Timer) -> Score:
        """Score `inp`; time the stages with `t.stage(...)`; raise CheckFailure if it cannot."""


@dataclass(frozen=True)
class StubCheck:
    """Placeholder until the owner swaps in the real check. Scores nothing, so it never passes.

    `error` is a non-pass status: the policy sends the case to review with CHECK_ERROR, and a
    run on stubs can never come out GREEN.
    """

    name: str
    number: int

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        return check_result(
            self.name,
            cfg,
            Timer(),
            status="error",
            score=None,
            reasons=["STUB_NOT_IMPLEMENTED"],
            evidence={"stub": True, "subject_id": inp.subject_id},
            model_version="stub-0",
        )
