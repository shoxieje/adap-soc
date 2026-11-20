"""The service layer: the one place that wires the agent, the checks and the policy together.

The API routes and `eval/run_batch.py` both call this, so the batch run exercises the same code
path as the deployed app (architecture §8). The agent never imports this module (S-13).
"""

import hashlib
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Protocol

import pandas as pd

from ekyc.agent.llm import DisabledLLM, LLMClient
from ekyc.agent.onboarding.graph import build_onboarding_graph
from ekyc.checks.registry import ONBOARDING_CHECKS
from ekyc.contracts.alert import Alert, AlertExplanation
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.decision import Decision
from ekyc.contracts.thresholds import Thresholds
from ekyc.policy.engine import (
    POLICY_CODE_VERSION,
    RetakeRequest,
    evaluate,
    transaction_alert,
)
from ekyc.policy.thresholds import load_thresholds, thresholds_fingerprint
from ekyc.risk.aml.model import AmlModel
from ekyc.risk.replay.config import C1Config
from ekyc.risk.replay.window import AlertCandidate, score_window, windows


def run_onboarding(
    case_id: str,
    *,
    as_of: date,
    card_retakes: int,
    llm: LLMClient | None = None,
    thresholds: Thresholds | None = None,
) -> Decision | RetakeRequest:
    """`as_of` is the day of the card capture: the API passes the capture date, the batch
    runner the applicant set's date, so a rerun gives the same outcome on any day.
    `card_retakes` is how many card retakes policy R1b already asked for in this case."""
    th = thresholds if thresholds is not None else load_thresholds()

    def run_check(name: str, subject_id: str) -> CheckResult:
        return ONBOARDING_CHECKS[name].run(
            CheckInput(subject_id=subject_id, as_of=as_of), th.checks[name]
        )

    graph = build_onboarding_graph(
        check_order=list(ONBOARDING_CHECKS),
        run_check=run_check,
        llm=llm if llm is not None else DisabledLLM(),
    )
    final = graph.invoke(
        {"case_id": case_id, "results": [], "next_action": None},
        config={"recursion_limit": 100},
    )
    version = f"{POLICY_CODE_VERSION}+{thresholds_fingerprint(th)[:12]}"
    return evaluate(
        case_id,
        final["results"],
        th,
        card_retakes=card_retakes,
        policy_version=version,
    )


class AlertStore(Protocol):
    """Where opened alerts go (the alert table). One alert per `(account_id, window_start)`.

    A scored alert is never replaced, and a CHECK_ERROR alert never replaces anything. A
    CHECK_ERROR alert (#12 errored, `score is None`, no explanation) on which no case is open
    yet (`case_id is None`) is replaced by the scored alert of a later replay of the same
    window: restoring the model and replaying again stores the score and the explanation,
    under the same `alert_id`. Once a case is open on it, the case decides and the alert stays.
    If the later replay flags nothing for the account, the CHECK_ERROR alert stays too, for a
    reviewer to close.
    """

    def open(self, alert: Alert, explanation: AlertExplanation | None) -> bool:
        """Store the alert, and its explanation under `alert.explanation_ref`, unless the rule
        above keeps the stored one. True when this call stored it (opened or replaced)."""
        ...


def c1_thresholds(base: Thresholds, c1: C1Config) -> Thresholds:
    """`base` with the C1 placeholder as the T1 threshold, which `thresholds.yaml` leaves empty."""
    aml = base.checks["aml"].model_copy(update={"threshold": c1.threshold})
    return base.model_copy(update={"checks": {**base.checks, "aml": aml}})


def _t1_flag(thresholds: Thresholds) -> Callable[[float], bool]:
    """T1 itself as the replay's `is_flagged`, so the window code holds no second copy."""
    cfg = thresholds.checks["aml"]

    def is_flagged(score: float) -> bool:
        aml = CheckResult(
            check="aml",
            score=score,
            direction=cfg.direction,
            threshold=cfg.threshold,
            grey_zone=cfg.grey_zone,
            status="pass",
            reasons=[],
            evidence={},
            model_version="replay",
            latency_ms=0,
        )
        return transaction_alert(aml, thresholds) is not None

    return is_flagged


def replay_aml_windows(
    df: pd.DataFrame,
    *,
    model: AmlModel | CheckResult,
    thresholds: Thresholds,
    fx: dict[str, Decimal],
    store: AlertStore,
) -> list[Alert]:
    """Replay `df` one calendar day at a time and open T1's alerts; return those the store
    took (newly opened, or replacing a CHECK_ERROR alert).

    `model` is the pinned #12 model, or the `error` result `load_model` gives when it is
    missing, unreadable or not the pinned file. T1 then opens a CHECK_ERROR alert (it is never
    dropped): one per sending account and window, holding all its transactions, with no score
    and with #12's reasons.
    An alert opens a review case later; nothing here locks an account (D-008).
    """
    threshold = thresholds.checks["aml"].threshold
    opened: list[Alert] = []
    for start, end, day in windows(df):
        found: list[tuple[str, AlertCandidate | None, AlertExplanation | None]]
        error = None
        if isinstance(model, AmlModel):
            candidates = score_window(model, day, fx, is_flagged=_t1_flag(thresholds))
            found = [(c.account_id, c, c.explanation) for c in candidates]
        else:
            if model.status != "error":
                raise ValueError(
                    "`model` is an AmlModel or the error result of load_model"
                )
            error = transaction_alert(model, thresholds)
            found = (
                [(account, None, None) for account in sorted(set(day["from_account"]))]
                if error is not None
                else []
            )
        for account, candidate, explanation in found:
            # an account id "<bank>/<account>" may hold any character but "/" and spaces: a
            # digest of it keeps ids distinct and safe in a route or a ref
            digest = hashlib.sha256(account.encode()).hexdigest()[:16]
            alert_id = f"aml-{digest}-{start:%Y%m%d}"
            sent = day[day["from_account"] == account]
            alert = Alert(
                alert_id=alert_id,
                account_id=account,
                counterparty_account_ids=(
                    candidate.counterparty_account_ids
                    if candidate
                    else list(dict.fromkeys(sent["to_account"]))
                ),
                window_start=start,
                window_end=end,
                opened_at=end,  # a window is scored when it closes (D-040)
                transaction_ids=(
                    candidate.transaction_ids if candidate else list(sent["txn_id"])
                ),
                score=candidate.score if candidate else None,
                threshold=threshold,
                velocity_rule_hits=candidate.velocity_rule_hits if candidate else [],
                explanation_ref=(
                    f"alert-explanation/{alert_id}" if explanation else None
                ),
                flag="CHECK_ERROR" if error is not None else None,
                error_reasons=(
                    list(model.reasons) if isinstance(model, CheckResult) else []
                ),
            )
            if store.open(alert, explanation):
                opened.append(alert)
    return opened
