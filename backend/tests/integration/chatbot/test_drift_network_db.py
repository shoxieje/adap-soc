"""`get_aml_drift_and_network_overview` on Postgres, beside `GET /aml/network` on the same rows
(`tests/integration/utils/aml_network.py`), with a drift report for each run."""

from collections.abc import Generator
from datetime import datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlmodel import Session, col

from app.api.routes.cases import mask_id_number
from app.chatbot.tools_analytics import get_aml_drift_and_network_overview
from app.core.config import settings
from app.models import DriftReportRow
from ekyc.contracts.chatbot import DriftNetworkData, ToolResponse
from tests.integration.utils.aml_network import (
    D7,
    HUB_PAYERS,
    NOW,
    OLD,
    seeded_network,
)


def _report(run: str, txns: int, alerts: int, flagged: bool) -> DriftReportRow:
    start = datetime.combine(D7, time())
    return DriftReportRow(
        run_id=run,
        window_start=start,
        window_end=start + timedelta(days=1),
        txn_count=txns,
        alert_count=alerts,
        alert_rate=alerts / txns,
        score_psi=0.31 if flagged else 0.02,
        feature_psi={"amount_paid": 0.05},
        flagged=flagged,
    )


@pytest.fixture
def seeded(db: Session) -> Generator[None]:
    with seeded_network(db):
        db.add_all([_report(NOW, 4000, 18, False), _report(OLD, 9, 9, True)])
        db.commit()
        try:
            yield
        finally:
            db.rollback()
            db.connection().execute(
                delete(DriftReportRow).where(col(DriftReportRow.run_id).in_([OLD, NOW]))
            )
            db.commit()


def _overview(db: Session, **kwargs: Any) -> DriftNetworkData:
    out = get_aml_drift_and_network_overview(db, calendar_mode="file", **kwargs)
    ToolResponse.model_validate(out)
    assert out["status"] == "ok", out
    assert out["meta"]["run_id"] == NOW
    return DriftNetworkData.model_validate(out["data"])


@pytest.mark.usefixtures("seeded")
def test_the_drift_days_are_the_current_runs_reports(db: Session) -> None:
    d = _overview(db)
    [day] = d.drift_days  # the run has played 7 Sep only
    assert (day.date, day.txn_count, day.alert_count) == (D7, 4000, 18)
    assert day.alert_rate_pct == 0.45
    assert d.any_drift_flagged is False  # the old run's flagged report is not read


@pytest.mark.usefixtures("seeded")
def test_the_network_agrees_with_the_network_screen(
    db: Session, client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    screen = client.get(
        f"{settings.API_V1_STR}/aml/network", headers=superuser_token_headers
    ).json()
    net = _overview(db, top_clusters=10).open_network_summary

    assert net.open_alerts_total == screen["alerts"] == 3 + HUB_PAYERS
    assert net.cluster_count == len(screen["clusters"]) == 2 + HUB_PAYERS
    assert [c.cluster_id for c in net.top_clusters] == [
        mask_id_number(c["id"]) for c in screen["clusters"][:10]
    ]
    ids = [c.cluster_id for c in net.top_clusters]
    assert len(set(ids)) == len(ids)  # no two clusters masked alike on this seed
    assert net.multi_account_clusters == 1


@pytest.mark.usefixtures("seeded")
def test_a_decided_alert_and_an_alert_with_no_case_are_not_in_the_network(
    db: Session,
) -> None:
    top = _overview(db, top_clusters=1).open_network_summary.top_clusters[0]
    # NW/D (decided) and NW/E (no case) also pay NW/X: they would have joined this cluster
    assert (top.cluster_id, top.alert_count, top.node_count) == ("•W/A", 2, 4)
    assert top.top_reason_codes == [
        "BURST_OUT",
        "FAN_OUT_COUNTERPARTIES",
        "RAPID_FAN_OUT",
    ]
