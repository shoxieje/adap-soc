"""The open AML alerts of the current replay run as clusters of accounts (`app.aml_network`),
linked by every payment of an alert account in the bank's last week."""

from collections import defaultdict
from typing import Any

from fastapi import APIRouter
from sqlalchemy import text
from sqlmodel import col, select

from app.aml_network import WINDOW, AmlNetwork, NetworkAlert, Payment, build_network
from app.api.deps import ReviewerUser, SessionDep
from app.api.routes.bank import _holders
from app.bank import seen, to_usd
from app.models import AlertRow, ReviewCase
from app.replay import current_run

router = APIRouter(tags=["bank"])


def _features(explanation: dict[str, Any] | None) -> dict[str, float]:
    total: dict[str, float] = defaultdict(float)
    for item in (explanation or {}).get("items", []):
        for c in item.get("contributions", []):
            total[c["feature"]] += float(c["shap"])
    return dict(total)


# Both index scans (from_account, at) and (to_account, at); an OR over the two columns makes
# Postgres read the whole week instead (2.7 s against 0.4 s on the demo bank).
PAYMENTS_SQL = """
SELECT t.txn_id, t.from_account, t.to_account, t.amount_paid, t.payment_currency
FROM bank_transaction t
WHERE t.from_account = ANY(:accounts) AND t.at >= :since AND t.at < :until
UNION
SELECT t.txn_id, t.from_account, t.to_account, t.amount_paid, t.payment_currency
FROM bank_transaction t
WHERE t.to_account = ANY(:accounts) AND t.at >= :since AND t.at < :until
"""


@router.get("/aml/network", response_model=AmlNetwork)
def read_network(session: SessionDep, _: ReviewerUser) -> Any:
    run = current_run(session)
    if run is None:
        return AmlNetwork(alerts=0, since=None, until=None, clusters=[])
    rows = session.exec(
        select(ReviewCase, AlertRow)
        .join(
            AlertRow,
            (col(AlertRow.run_id) == col(ReviewCase.run_id))
            & (col(AlertRow.alert_id) == col(ReviewCase.alert_id)),
        )
        .where(ReviewCase.run_id == run.run_id, ReviewCase.status != "decided")
    ).all()
    alerts = [
        NetworkAlert(
            case_id=c.case_id,
            account_id=a.account_id,
            score=a.score,
            threshold=a.threshold,
            opened_at=a.opened_at,
            rules=list(a.velocity_rule_hits or []),
            features=_features(a.explanation),
            trace_id=a.trace_id,
        )
        for c, a in rows
    ]
    s = seen(session)
    since = s.until - WINDOW
    accounts = sorted({a.account_id for a in alerts})
    payments = [
        Payment(
            txn_id=str(r.txn_id),
            from_account=r.from_account,
            to_account=r.to_account,
            amount_usd=to_usd(r.amount_paid, r.payment_currency),
        )
        for r in session.connection().execute(
            text(PAYMENTS_SQL),
            {"accounts": accounts, "since": since, "until": s.until},
        )
    ]
    ids = set(accounts) | {x for p in payments for x in (p.from_account, p.to_account)}
    return build_network(
        alerts,
        payments,
        _holders(session, ids),
        since=s.shown(since),
        until=s.shown(s.until),
    )
