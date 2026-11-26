"""The open AML alerts of the current replay run as clusters of accounts (`app.aml_network`)."""

from collections import defaultdict
from typing import Any

from fastapi import APIRouter
from sqlmodel import col, select

from app.aml_network import AmlNetwork, NetworkAlert, build_network
from app.api.deps import ReviewerUser, SessionDep
from app.api.routes.bank import _holders
from app.models import AlertRow, ReviewCase
from app.replay import current_run

router = APIRouter(tags=["bank"])


def _features(explanation: dict[str, Any] | None) -> dict[str, float]:
    total: dict[str, float] = defaultdict(float)
    for item in (explanation or {}).get("items", []):
        for c in item.get("contributions", []):
            total[c["feature"]] += float(c["shap"])
    return dict(total)


@router.get("/aml/network", response_model=AmlNetwork)
def read_network(session: SessionDep, _: ReviewerUser) -> Any:
    run = current_run(session)
    if run is None:
        return AmlNetwork(alerts=0, clusters=[])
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
            transactions=list(a.transactions or []),
        )
        for c, a in rows
    ]
    ids = {a.account_id for a in alerts} | {
        x
        for a in alerts
        for t in a.transactions
        for x in (t.get("from_account"), t.get("to_account"))
        if x
    }
    return build_network(alerts, _holders(session, ids))
