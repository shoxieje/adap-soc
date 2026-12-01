"""`GET /aml/network` on Postgres: the whole answer for one seeded run, as a specification
that holds while the open-alert query moves (`app.aml_network.open_network_alerts`)."""

from collections.abc import Generator
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.bank import to_usd
from app.core.config import settings
from tests.integration.utils.aml_network import (
    HOLDER,
    HUB_PAYERS,
    NOW,
    OPENED,
    seeded_network,
)

URL = f"{settings.API_V1_STR}/aml/network"
EURO = to_usd(Decimal("10"), "Euro")
EURO_10 = float(EURO)


@pytest.fixture
def seeded(db: Session) -> Generator[None]:
    with seeded_network(db):
        yield


def _alert(
    case: str, account: str, score: float | None, trace: str | None = None
) -> Any:
    return {
        "case_id": f"{NOW}-{case}",
        "account_id": account,
        "score": score,
        "threshold": 0.05,
        "opened_at": OPENED.isoformat(),
        "trace_id": trace,
    }


def _node(n: str, role: str, score: float | None, holder: str | None = None) -> Any:
    return {"id": n, "holder": holder or n, "role": role, "score": score}


def _edge(s: str, t: str, amount: float) -> Any:
    return {"source": s, "target": t, "amount_usd": amount, "count": 1}


def _hub(i: int) -> Any:
    acc = f"NW/H{i:02}"
    return {
        "id": acc,
        "score": None,
        "amount_usd": 1.0,
        "alerts": [_alert(f"H{i:02}", acc, None)],
        "nodes": [_node(acc, "alert", None), _node("NW/HUB", "counterparty", None)],
        "edges": [_edge(acc, "NW/HUB", 1.0)],
        "reasons": [],
    }


EXPECTED = {
    # not the decided alert, the one with no case, the old run's
    "alerts": 3 + HUB_PAYERS,
    "clusters": [
        {
            "id": "NW/A",
            "score": 0.9,
            "amount_usd": float(150 + EURO),  # transaction 2 is in both alerts, once
            "alerts": [
                _alert("A1", "NW/A", 0.9, "nwtracea1"),
                _alert("A2", "NW/B", 0.4),
            ],
            "nodes": [
                _node("NW/A", "alert", 0.9, HOLDER),
                _node("NW/B", "alert", 0.4),
                _node("NW/X", "counterparty", None),
                _node("NW/Y", "counterparty", None),
            ],
            "edges": [
                _edge("NW/A", "NW/B", 50.0),
                _edge("NW/A", "NW/X", 100.0),
                _edge("NW/B", "NW/Y", EURO_10),
            ],
            "reasons": [
                {"code": "BURST_OUT", "label": "Chuyển liên tiếp", "count": 1},
                {
                    "code": "FAN_OUT_COUNTERPARTIES",
                    "label": "Số tài khoản đã chuyển đến (tài khoản nhận)",
                    "count": 1,
                },
                {"code": "RAPID_FAN_OUT", "label": "Phân tán tiền nhanh", "count": 1},
            ],
        },
        {
            "id": "NW/C",
            "score": 0.7,
            "amount_usd": 30.0,
            "alerts": [_alert("A3", "NW/C", 0.7)],
            "nodes": [_node("NW/C", "alert", 0.7), _node("NW/Z", "counterparty", None)],
            "edges": [_edge("NW/C", "NW/Z", 30.0)],
            "reasons": [],
        },
        # the hub is paid by more than HUB alert accounts: it joins none of them
        *(_hub(i) for i in range(HUB_PAYERS)),
    ],
}


@pytest.mark.usefixtures("seeded")
def test_the_network_is_the_open_alerts_of_the_current_run(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    r = client.get(URL, headers=superuser_token_headers)

    assert r.status_code == 200, r.text
    assert r.json() == EXPECTED
