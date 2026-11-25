"""Transaction monitoring service flow: wires #12 AML scoring, T1 policy and alert storage."""

import hashlib
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from functools import partial
from typing import Any, Protocol

import numpy as np
import numpy.typing as npt
import pandas as pd

from ekyc.contracts.alert import Alert, AlertExplanation
from ekyc.contracts.check import CheckResult
from ekyc.contracts.thresholds import Thresholds
from ekyc.observe import observe
from ekyc.policy.engine import t1_flags, transaction_alert
from ekyc.risk.aml.model import AmlModel, inputs
from ekyc.risk.drift.psi import build_bin_profile
from ekyc.risk.replay.config import C1Config
from ekyc.risk.replay.window import AlertCandidate, score_window, windows
from ekyc.timing import Timer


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


def history_before(
    frame: pd.DataFrame | None, start: datetime, model: AmlModel
) -> pd.DataFrame | None:
    """The rows of `frame` a multi-day model reads for the window that opens at `start`: the
    `lookback_days - 1` days before it. None for a one-day model."""
    if frame is None or not model.lookback_days:
        return None
    lo = pd.Timestamp(start) - pd.Timedelta(days=model.lookback_days - 1)
    rows = frame[(frame["at"] >= lo) & (frame["at"] < pd.Timestamp(start))]
    return rows if len(rows) else None


def drift_baseline(
    train: pd.DataFrame,
    model: AmlModel,
    fx: dict[str, Decimal],
    *,
    first: datetime | None = None,
) -> dict[str, Any]:
    """The reference the drift report compares each replayed day with: #12's inputs and
    scores on the train days in `train` from `first` on, featured one window at a time as
    replay does (the earlier days of `train` are the history a multi-day model reads)."""
    xs = [
        inputs(
            day,
            fx,
            graph=model.uses_graph,
            days=model.lookback_days,
            history=history_before(train, start, model),
        )
        for start, _, day in windows(train)
        if first is None or start >= first
    ]
    return build_bin_profile(
        np.concatenate([model.score(x) for x in xs]), pd.concat(xs, axis=0)
    )


def replay_aml_windows(
    df: pd.DataFrame,
    *,
    model: AmlModel | CheckResult,
    thresholds: Thresholds,
    fx: dict[str, Decimal],
    store: AlertStore,
    on_scored: Callable[[pd.DataFrame, npt.NDArray[np.float64]], None] | None = None,
    history: pd.DataFrame | None = None,
) -> list[Alert]:
    """Replay `df` one calendar day at a time and open T1's alerts; return those the store
    took (newly opened, or replacing a CHECK_ERROR alert). `history` holds the days before
    `df`'s first that a multi-day model reads; later days of `df` are read from `df` itself.

    `model` is the pinned #12 model, or the `error` result `load_model` gives when it is
    missing, unreadable or not the pinned file. T1 then opens a CHECK_ERROR alert (it is never
    dropped): one per sending account and window, holding all its transactions, with no score
    and with #12's reasons.
    An alert opens a review case later; nothing here locks an account (D-008).
    """
    if not isinstance(model, AmlModel) and model.status != "error":
        raise ValueError("`model` is an AmlModel or the error result of load_model")
    opened: list[Alert] = []
    version = model.model_version if isinstance(model, AmlModel) else "unavailable"
    known = df if history is None else pd.concat([history, df])
    for start, end, day in windows(df):
        with observe(
            "replay.window",
            window=f"{start:%Y-%m-%d}",
            transactions=len(day),
            model_version=version,
        ) as o:
            alerts = _window_alerts(
                start,
                end,
                day,
                model=model,
                thresholds=thresholds,
                fx=fx,
                timer=o.timer,
                on_scored=on_scored,
                history=(
                    history_before(known, start, model)
                    if isinstance(model, AmlModel)
                    else None
                ),
            )
            new = [a for a, e in alerts if store.open(a, e)]
            o.note(
                alerts=len(alerts),
                opened=len(new),
                check_error=any(a.flag == "CHECK_ERROR" for a, _ in alerts),
            )
        opened += new
    return opened


def _window_alerts(
    start: datetime,
    end: datetime,
    day: pd.DataFrame,
    *,
    model: AmlModel | CheckResult,
    thresholds: Thresholds,
    fx: dict[str, Decimal],
    timer: Timer,
    on_scored: Callable[[pd.DataFrame, npt.NDArray[np.float64]], None] | None = None,
    history: pd.DataFrame | None = None,
) -> list[tuple[Alert, AlertExplanation | None]]:
    """T1's alerts of one window, with their explanations; the store decides which open."""
    threshold = thresholds.checks["aml"].threshold
    found: list[tuple[str, AlertCandidate | None, AlertExplanation | None]]
    error = None
    if isinstance(model, AmlModel):
        with timer.stage("score"):
            candidates = score_window(
                model,
                day,
                fx,
                is_flagged=partial(t1_flags, thresholds=thresholds),
                on_scored=on_scored,
                history=history,
            )
        found = [(c.account_id, c, c.explanation) for c in candidates]
    else:
        error = transaction_alert(model, thresholds)
        found = (
            [(account, None, None) for account in sorted(set(day["from_account"]))]
            if error is not None
            else []
        )
    alerts: list[tuple[Alert, AlertExplanation | None]] = []
    for account, candidate, explanation in found:
        # an account id "<bank>/<account>" may hold any character but "/" and spaces: a
        # digest of it keeps ids distinct and safe in a route or a ref
        digest = hashlib.sha256(account.encode()).hexdigest()[:16]
        alert_id = f"aml-{digest}-{start:%Y%m%d}"
        if candidate is not None:
            counterparties = candidate.counterparty_account_ids
            transactions = candidate.transaction_ids
        else:  # a CHECK_ERROR alert holds every transaction the account sent
            sent = day[day["from_account"] == account]
            counterparties = list(dict.fromkeys(sent["to_account"]))
            transactions = list(sent["txn_id"])
        alert = Alert(
            alert_id=alert_id,
            account_id=account,
            counterparty_account_ids=counterparties,
            window_start=start,
            window_end=end,
            opened_at=end,  # a window is scored when it closes (D-040)
            transaction_ids=transactions,
            score=candidate.score if candidate else None,
            threshold=threshold,
            velocity_rule_hits=candidate.velocity_rule_hits if candidate else [],
            explanation_ref=(f"alert-explanation/{alert_id}" if explanation else None),
            flag="CHECK_ERROR" if error is not None else None,
            error_reasons=(
                list(model.reasons) if isinstance(model, CheckResult) else []
            ),
        )
        alerts.append((alert, explanation))
    return alerts
