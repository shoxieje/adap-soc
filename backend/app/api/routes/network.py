"""The open AML alerts of the current replay run as clusters of accounts (`app.aml_network`)."""

from typing import Any

from fastapi import APIRouter

from app.aml_network import AmlNetwork, build_network, open_network_alerts
from app.api.deps import ReviewerUser, SessionDep
from app.api.routes.bank import _holders
from app.replay import current_run

router = APIRouter(tags=["bank"])


@router.get("/aml/network", response_model=AmlNetwork)
def read_network(session: SessionDep, _: ReviewerUser) -> Any:
    run = current_run(session)
    if run is None:
        return AmlNetwork(alerts=0, clusters=[])
    alerts = open_network_alerts(session, run)
    ids = {a.account_id for a in alerts} | {
        x
        for a in alerts
        for t in a.transactions
        for x in (t.get("from_account"), t.get("to_account"))
        if x
    }
    return build_network(alerts, _holders(session, ids))
