"""Policy v3 (architecture §6): CheckResults + thresholds.yaml -> outcome + rule trace.

A pure function. No I/O, no clock, no randomness, no LLM. The outcome does not depend on the
order of the results (eval-plan S-14).

Rules the architecture table does not name yet (M2's call):
- R6: any other non-pass (a `fail` or `error` not covered by R1-R4, or a required check that
  is missing) -> AMBER. Without it an uncovered failure could fall through to GREEN.
- R1b reads "OCR confidence below the field threshold" as: the `ocr` result has status `grey`.
  R1b also covers a card field #3 could not read at all (missing or unreadable) while OCR
  itself ran (an OCR `error` is an outage: a retake would not help). R1b counts against the
  quality budget: the caller passes `card_retakes`, the card retakes R1b already asked for in
  this case, and at `retry_budgets.quality_per_step` the hits stand and a reviewer looks. The
  budget is an input, not a hope, so no input loops forever.
"""

import math
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from ekyc.checks.base import status_from_score
from ekyc.contracts.check import CheckResult
from ekyc.contracts.decision import Decision, Flag, Outcome, RuleHit
from ekyc.contracts.thresholds import Thresholds

POLICY_CODE_VERSION = "v3"

_FACE_OR_LIVENESS = frozenset({"face_match", "liveness"})
# #3 reason codes for a card field it could not read
_UNREAD_FIELD = frozenset({"MISSING_FIELD", "UNREADABLE_FIELD"})

_FLAG_BY_CHECK: dict[str, Flag] = {
    "capture_quality": "RETRY_EXHAUSTED",
    "quality_gate": "RETRY_EXHAUSTED",
    "document_type": "DOCUMENT_UNCERTAIN",
    "ocr": "OCR_UNCERTAIN",
    "cccd_rules": "ID_RULE_VIOLATION",
    "forgery": "FORGED_DOCUMENT",
    "face_match": "FACE_MISMATCH",
    "liveness": "SPOOF_SUSPECTED",
    "deepfake": "DEEPFAKE_SUSPECTED",
    "blacklist": "BLACKLISTED",
    "duplicate_face": "DUPLICATE_IDENTITY",
    "attempt_pattern": "SUSPICIOUS_ATTEMPTS",
}


class DocumentRequest(BaseModel):
    """A bounded, deterministic recovery request; never a fraud verdict."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    kind: Literal["retake", "unsupported", "uncertain"] = "retake"
    target: Literal["doc_upload"]
    rule_trace: list[RuleHit]
    policy_version: str

    @property
    def retake_hint(self) -> str | None:
        if self.rule_trace and self.rule_trace[0].rule in {"R1b", "Q1", "D1"}:
            hint = self.rule_trace[0].inputs.get("retake_hint")
            if isinstance(hint, str):
                return hint
        return None


def _is_glare_reason(reason: str) -> bool:
    code = reason.upper()
    return code in {"GLARE", "GLARE_DETECTED"} or code.startswith("GLARE_")


def _flag(r: CheckResult) -> Flag:
    if r.status == "error":
        return "CHECK_ERROR"
    if r.check == "document_type" and "DOCUMENT_UNSUPPORTED" in r.reasons:
        return "DOCUMENT_UNSUPPORTED"
    return _FLAG_BY_CHECK[r.check]


def _hit(rule: str, r: CheckResult, effect: Outcome) -> RuleHit:
    inputs: dict[str, float | int | str | bool | None] = {
        r.check: r.score,
        "status": r.status,
    }
    if r.reasons:
        inputs["reasons"] = ",".join(r.reasons)
    return RuleHit(
        rule=rule,
        inputs=inputs,
        effect=effect,
        flag=_flag(r),
    )


def _flags(hits: Sequence[RuleHit]) -> list[Flag]:
    """One flag per reason, RED reasons first, then in rule-trace order."""
    ordered = [h for h in hits if h.effect == "RED"] + [
        h for h in hits if h.effect != "RED"
    ]
    return list(dict.fromkeys(h.flag for h in ordered if h.flag is not None))


def evaluate(
    case_id: str,
    results: Sequence[CheckResult],
    thresholds: Thresholds,
    *,
    card_retakes: int,
    review_requested: bool = False,
    policy_version: str = POLICY_CODE_VERSION,
) -> Decision | DocumentRequest:
    if card_retakes < 0:
        raise ValueError("card_retakes cannot be negative")
    by_check = {r.check: r for r in results}
    if len(by_check) != len(results):
        raise ValueError(
            "one CheckResult per check: pass the final result of each check"
        )
    unknown = sorted(by_check.keys() - set(thresholds.required_checks))
    if unknown:
        raise ValueError(f"not onboarding checks: {', '.join(unknown)}")

    ocr = by_check.get("ocr")
    cccd = by_check.get("cccd_rules")
    r1b = (
        cccd is not None
        and ocr is not None
        and card_retakes < thresholds.retry_budgets.quality_per_step
        and (
            (cccd.status in ("fail", "hard_fail") and ocr.status == "grey")
            or (
                cccd.status == "error"
                and ocr.status != "error"
                and bool(_UNREAD_FIELD & set(cccd.reasons))
            )
        )
    )

    hits: list[RuleHit] = []
    for r in sorted(results, key=lambda x: x.check):
        if r.status == "pass":
            continue
        if r.check == "deepfake":
            hits.append(_hit("R2b", r, "AMBER"))  # report-only: never RED on its own
        elif r.status == "hard_fail":
            hits.append(_hit("R1", r, "RED"))
        elif r.status == "fail" and r.check in _FACE_OR_LIVENESS:
            # the graph calls policy only after the retake budget is spent
            hits.append(_hit("R2", r, "RED"))
        elif r.check in ("attempt_pattern", "capture_quality", "quality_gate"):
            # attempt pattern flagged, or quality retry budget exhausted
            hits.append(_hit("R4", r, "AMBER"))
        elif r.status == "grey":
            hits.append(_hit("R3", r, "AMBER"))
        else:
            hits.append(_hit("R6", r, "AMBER"))

    missing = sorted(set(thresholds.required_checks) - by_check.keys())
    if missing:
        hits.append(
            RuleHit(
                rule="R6",
                inputs={"missing": ",".join(missing)},
                effect="AMBER",
                flag="CHECK_MISSING",
            )
        )

    # R1b: the card's fields may be misread -> retake, unless another check already makes
    # the case RED (then the ID-rule hit stays in the trace).
    others = [h for h in hits if "cccd_rules" not in h.inputs]
    capture = by_check.get("capture_quality")
    document = by_check.get("document_type")
    quality = (
        capture
        if capture is not None and capture.status != "pass"
        else by_check.get("quality_gate")
        if document is None or document.status == "pass"
        else None
    )
    if (
        quality is not None
        and quality.status in {"fail", "grey"}
        and not review_requested
        and card_retakes < thresholds.retry_budgets.quality_per_step
        and not any(h.effect == "RED" for h in hits)
    ):
        hint = (
            "lighting"
            if any(
                _is_glare_reason(r) or r == "CAPTURE_LOW_CONTRAST"
                for r in quality.reasons
            )
            else "blur"
            if "CARD_BLURRED" in quality.reasons
            else "frame"
        )
        return DocumentRequest(
            case_id=case_id,
            target="doc_upload",
            policy_version=policy_version,
            rule_trace=[
                RuleHit(
                    rule="Q1",
                    inputs={"retake_hint": hint, "card_retakes": card_retakes},
                    effect="request_retake",
                ),
                *(
                    h
                    for h in hits
                    if "quality_gate" not in h.inputs
                    and "capture_quality" not in h.inputs
                ),
            ],
        )
    document = by_check.get("document_type")
    if (
        document is not None
        and document.status in {"fail", "grey"}
        and (capture is None or capture.status == "pass")
        and not any(h.effect == "RED" for h in hits)
    ):
        unsupported = (
            document.status == "fail" and "DOCUMENT_UNSUPPORTED" in document.reasons
        )
        if (
            not review_requested
            and card_retakes < thresholds.retry_budgets.quality_per_step
        ):
            kind: Literal["retake", "unsupported", "uncertain"] = (
                "uncertain"
                if document.status == "grey"
                else "unsupported"
                if unsupported
                else "retake"
            )
            return DocumentRequest(
                case_id=case_id,
                kind=kind,
                target="doc_upload",
                policy_version=policy_version,
                rule_trace=[
                    RuleHit(
                        rule="D1",
                        inputs={
                            "document_type": document.status,
                            "card_retakes": card_retakes,
                            "retake_hint": "side"
                            if "WRONG_DOCUMENT_SIDE" in document.reasons
                            else "frame",
                        },
                        effect="request_document"
                        if kind == "unsupported"
                        else "request_retake",
                    ),
                    *hits,
                ],
            )
    if review_requested:
        hits.append(
            RuleHit(
                rule="D2",
                inputs={"review_requested": True},
                effect="AMBER",
                flag="REVIEW_REQUESTED",
            )
        )
    if r1b and not review_requested and not any(h.effect == "RED" for h in others):
        assert cccd is not None and ocr is not None
        quality = by_check.get("quality_gate")
        ocr_hint = {
            "retake_hint": "lighting"
            if quality is not None
            and quality.status != "pass"
            and any(_is_glare_reason(reason) for reason in quality.reasons)
            else "frame"
        }
        trace = [
            RuleHit(
                rule="R1b",
                inputs={
                    "cccd_rules": cccd.status,
                    "ocr": ocr.status,
                    "card_retakes": card_retakes,
                    **ocr_hint,
                },
                effect="request_retake",
            ),
            *others,
        ]
        return DocumentRequest(
            case_id=case_id,
            target="doc_upload",
            rule_trace=trace,
            policy_version=policy_version,
        )

    if not hits:
        hits.append(
            RuleHit(rule="R5", inputs={"checks_passed": len(results)}, effect="GREEN")
        )

    effects = {h.effect for h in hits}
    outcome: Outcome = (
        "RED" if "RED" in effects else "AMBER" if "AMBER" in effects else "GREEN"
    )
    return Decision(
        case_id=case_id,
        outcome=outcome,
        decided_by="policy",
        rule_trace=hits,
        flags=_flags(hits),
        policy_version=policy_version,
    )


def t1_flags(score: float, thresholds: Thresholds) -> bool:
    """T1's cut on one #12 score: the status `status_from_score` gives it is not `pass`, the
    one score-to-status rule of every check. An untuned threshold (`null`, the C1 rule) flags
    nothing. `aml` has no grey zone or hard threshold (`Thresholds` refuses them), so the cut
    is exactly score >= threshold."""
    cfg = thresholds.checks["aml"]
    return cfg.threshold is not None and status_from_score(score, cfg) != "pass"


def transaction_alert(aml: CheckResult, thresholds: Thresholds) -> RuleHit | None:
    """T1: an AML score (#12) at or above its threshold opens an alert -> HITL.

    Velocity rules are features of #12 and evidence on the alert, never a separate trigger, so
    the live false-alarm rate is the one measured at the operating point. A #12 error, or a
    score that is not a finite number, also opens an alert (CHECK_ERROR): it is never dropped.

    There is no lock function anywhere in the codebase. Only a reviewer locks (D-008).
    """
    if aml.check != "aml":
        raise ValueError(f"T1 takes the #12 AML result, not {aml.check!r}")
    score = aml.score
    if aml.status == "error" or score is None or not math.isfinite(score):
        return RuleHit(
            rule="T1",
            inputs={"aml": None, "status": aml.status},
            effect="alert",
            flag="CHECK_ERROR",
        )
    if not t1_flags(score, thresholds):
        return None
    return RuleHit(
        rule="T1",
        inputs={"aml": score, "threshold": thresholds.checks["aml"].threshold},
        effect="alert",
    )
