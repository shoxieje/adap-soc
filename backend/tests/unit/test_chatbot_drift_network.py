"""`get_aml_drift_and_network_overview`: the drift reports of the played days and the open
alerts of the current run as a network. No database."""

import json
import re
from datetime import date, datetime
from typing import Any, cast

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session

from app import aml_network
from app.aml_network import HUB, NetworkAlert
from app.api.routes.cases import mask_id_number
from app.chatbot import _analytics_sql as q
from app.chatbot import tools_analytics as t
from app.chatbot._common import ClockSnapshot, DayWindow
from app.chatbot.tools_knowledge import list_aml_rules
from app.models import BusinessClock
from ekyc.agent.copilot.evidence import contains_pii
from ekyc.contracts.chatbot import (
    TOP_CLUSTERS_MAX,
    DriftNetworkData,
    RefusalData,
    ToolResponse,
)
from ekyc.risk.drift.psi import PSI_FLAG_THRESHOLD
from ekyc.risk.replay.clock import REPLAY_DAYS

RUN = "run-now"
D7, D8, D9, D10 = REPLAY_DAYS
AT = datetime(2022, 9, 8)


def clock(offset: int = 0, last: date | None = D9) -> ClockSnapshot:
    return ClockSnapshot(
        run_id=RUN, offset_days=offset, last_day=last, replay_days=REPLAY_DAYS
    )


def drift(
    day: date, txns: int, alerts: int, psi: float | None = 0.01, flagged: bool = False
) -> q.DriftFact:
    return q.DriftFact(
        file_day=day,
        txn_count=txns,
        alert_count=alerts,
        score_psi=psi,
        feature_psi={"amount_paid": 0.03},
        flagged=flagged,
    )


def alert(
    case: str,
    account: str,
    score: float | None,
    pays: list[tuple[str, str]],
    rules: tuple[str, ...] = (),
) -> NetworkAlert:
    return NetworkAlert(
        case_id=case,
        account_id=account,
        score=score,
        threshold=0.05,
        opened_at=AT,
        rules=list(rules),
        features={},
        trace_id=None,
        transactions=[
            {
                "from_account": src,
                "to_account": dst,
                "amount_paid": "10.005",
                "currency_paid": "US Dollar",
            }
            for src, dst in pays
        ],
    )


LINKED = [
    alert("c1", "A", 0.9, [("A", "B")], ("RAPID_FAN_OUT", "BURST_OUT")),
    alert("c2", "B", 0.4, [("B", "X")], ("BURST_OUT",)),
]
SINGLE = [alert("c3", "C", 0.7, [("C", "Y")])]


def window(found: DayWindow | ToolResponse) -> DayWindow:
    assert isinstance(found, DayWindow)
    return found


def overview(
    drift_rows: list[q.DriftFact],
    alerts: list[NetworkAlert],
    *,
    top_clusters: int = 5,
    days: tuple[date | None, date | None] = (None, None),
) -> dict[str, Any]:
    found = window(t.drift_window(clock(), *days, "file", "x"))
    out = t.overview(
        found, drift_rows, alerts, top_clusters=top_clusters, fx_hash="h"
    ).as_dict()
    ToolResponse.model_validate(out)
    DriftNetworkData.model_validate(out["data"])
    return out


# ---- the drift days ---------------------------------------------------------------------


def test_an_unset_start_or_end_is_the_first_or_last_played_day() -> None:
    assert window(t.drift_window(clock(), None, None, "file", "x")).file_days == (
        D7,
        D8,
        D9,
    )
    assert window(t.drift_window(clock(), D8, None, "file", "x")).file_days == (D8, D9)
    assert window(t.drift_window(clock(), None, D8, "file", "x")).file_days == (D7, D8)


def test_the_business_calendar_moves_the_asked_dates() -> None:
    found = window(
        t.drift_window(clock(offset=10), date(2022, 9, 18), None, "business", "x")
    )
    assert found.file_days == (D8, D9)
    assert found.shown_days == (date(2022, 9, 18), date(2022, 9, 19))


@pytest.mark.parametrize(
    ("snapshot", "days"),
    [
        (None, (None, None)),
        (clock(last=None), (None, None)),
        (clock(), (D10, None)),
        (clock(), (None, date(2022, 9, 6))),
    ],
)
def test_no_played_day_asked_is_empty(
    snapshot: ClockSnapshot | None, days: tuple[date | None, date | None]
) -> None:
    out = t.drift_window(snapshot, *days, "file", "x")
    assert isinstance(out, ToolResponse)
    assert out.status == "empty"
    assert out.meta.note


def test_a_drift_day_is_the_stored_report() -> None:
    out = overview([drift(D7, 2000, 3, psi=0.5, flagged=True), drift(D8, 300, 0)], [])
    d = DriftNetworkData.model_validate(out["data"])
    first, second, third = d.drift_days
    assert (first.date, first.txn_count, first.alert_count) == (D7, 2000, 3)
    assert first.alert_rate_pct == 0.15
    assert first.score_psi == 0.5
    assert first.feature_psi == {"amount_paid": 0.03}
    assert first.flagged is True
    assert second.alert_rate_pct == 0.0
    assert d.any_drift_flagged is True
    assert d.psi_threshold == PSI_FLAG_THRESHOLD
    # a played day with no report monitored nothing
    assert (third.date, third.txn_count, third.alert_rate_pct) == (D9, 0, 0.0)
    assert (third.score_psi, third.feature_psi, third.flagged) == (None, {}, False)


def test_the_flag_is_read_not_recomputed() -> None:
    out = overview([drift(D7, 100, 1, psi=0.9, flagged=False)], [])
    assert out["data"]["drift_days"][0]["flagged"] is False
    assert out["data"]["any_drift_flagged"] is False


def test_the_alert_rate_has_four_decimals() -> None:
    out = overview([drift(D7, 3, 1)], [], days=(D7, D7))
    assert out["data"]["drift_days"][0]["alert_rate_pct"] == 33.3333


def test_a_drift_day_is_shown_in_the_calendar_asked() -> None:
    found = window(t.drift_window(clock(offset=10), None, None, "business", "x"))
    out = t.overview(found, [drift(D7, 10, 1)], [], top_clusters=5, fx_hash="h")
    assert out.data["drift_days"][0]["date"] == "2022-09-17"


# ---- the network ------------------------------------------------------------------------


def test_the_network_counts_every_open_alert_and_cluster() -> None:
    net = overview([], LINKED + SINGLE)["data"]["open_network_summary"]
    assert net["open_alerts_total"] == 3
    assert net["cluster_count"] == 2
    assert net["multi_account_clusters"] == 1  # A and B
    assert net["hub_exclusion_threshold"] == HUB


def test_the_clusters_are_the_strongest_first_and_cut_to_top_clusters() -> None:
    net = overview([], LINKED + SINGLE, top_clusters=1)["data"]["open_network_summary"]
    assert net["cluster_count"] == 2
    [top] = net["top_clusters"]
    assert (
        top
        == {
            "cluster_id": "•",  # "A", masked whole: 3 characters or fewer
            "max_score": 0.9,
            "alert_count": 2,
            "node_count": 3,  # A, B, X
            "edge_count": 2,
            "total_amount_usd_estimate_fx_v1": "20.02",  # 10.01 twice, as the network adds it
            "top_reason_codes": ["BURST_OUT", "RAPID_FAN_OUT"],
            "top_reason_names_vi": ["Chuyển liên tiếp", "Phân tán tiền nhanh"],
        }
    )


def test_the_reason_names_are_the_rule_catalogs() -> None:
    names = {r["rule_id"]: r["name_vi"] for r in list_aml_rules("all")["data"]["rules"]}
    net = overview([], LINKED)["data"]["open_network_summary"]
    [top] = net["top_clusters"]
    assert top["top_reason_names_vi"] == [names[c] for c in top["top_reason_codes"]]


def test_a_cluster_keeps_its_three_most_common_reasons() -> None:
    many = [
        alert("c1", "A", 0.9, [("A", "B")], ("RAPID_FAN_OUT", "BURST_OUT")),
        alert("c2", "B", 0.4, [("B", "X")], ("BURST_OUT", "PASS_THROUGH")),
        alert("c3", "X", 0.4, [("X", "A")], ("RAPID_FAN_IN", "BURST_OUT")),
    ]
    [top] = overview([], many)["data"]["open_network_summary"]["top_clusters"]
    assert top["top_reason_codes"] == ["BURST_OUT", "PASS_THROUGH", "RAPID_FAN_IN"]


def test_no_open_alert_is_an_ok_network_of_nothing() -> None:
    out = overview([drift(D7, 10, 0)], [])
    assert out["status"] == "ok"
    assert out["data"]["open_network_summary"] == {
        "open_alerts_total": 0,
        "cluster_count": 0,
        "multi_account_clusters": 0,
        "hub_exclusion_threshold": HUB,
        "top_clusters": [],
    }


def test_the_network_gets_no_holder_name(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, str]] = []
    real = aml_network.build_network

    def spy(alerts: list[NetworkAlert], holders: dict[str, str]) -> Any:
        seen.append(holders)
        return real(alerts, holders)

    monkeypatch.setattr(t, "build_network", spy)
    overview([], LINKED)
    assert seen == [{}]


def test_a_cluster_id_is_masked_as_the_case_screen_masks_an_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The Lead's decision: on, with `mask_id_number` (`app/api/routes/cases.py`), the
    last 3 characters kept (AGENTS.md: masked ID = last 3 digits)."""
    assert t.MASK_ACCOUNT_IDS is True
    assert t.format_cluster_id("70/100428660") == "•••••••••660"
    assert t.format_cluster_id("011318/800836F80") == mask_id_number("011318/800836F80")
    monkeypatch.setattr(t, "MASK_ACCOUNT_IDS", False)
    assert t.format_cluster_id("70/100428660") == "70/100428660"


REAL_LIKE = [
    alert(
        "c1", "70/100428660", 0.9, [("70/100428660", "12/800912441")], ("BURST_OUT",)
    ),
    alert("c2", "12/800912441", 0.4, [("12/800912441", "3/8000ABC12")]),
    alert("c3", "011318/800836F80", 0.7, [("011318/800836F80", "1/800000001")]),
]


def test_no_tool_output_holds_an_account_id() -> None:
    out = overview([], REAL_LIKE)
    tops = out["data"]["open_network_summary"]["top_clusters"]
    assert [c["cluster_id"] for c in tops] == ["•••••••••441", "•••••••••••••F80"]
    text = json.dumps(out, ensure_ascii=False)
    assert not re.search(r"\d{1,6}/\d{7,}", text)
    assert contains_pii(text) is False


def test_unmasked_ids_are_as_before(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(t, "MASK_ACCOUNT_IDS", False)
    out = overview([], REAL_LIKE)
    tops = out["data"]["open_network_summary"]["top_clusters"]
    assert [c["cluster_id"] for c in tops] == ["12/800912441", "011318/800836F80"]
    assert contains_pii(json.dumps(out, ensure_ascii=False)) is True


def test_meta_says_the_network_is_not_filtered_by_date_and_is_approximate() -> None:
    meta = overview([], LINKED)["meta"]
    assert meta["run_id"] == RUN
    assert meta["fx_version"] == "fx_v1"
    assert meta["usd_basis"] == "estimate"
    assert meta["fx_sha256"] == "h"
    assert "không lọc theo ngày" in meta["note"]
    assert "xấp xỉ" in meta["note"]


# ---- the tool ----------------------------------------------------------------------------


class _NoSession:
    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"session.{name} used")


NO_DB = cast(Session, _NoSession())


@pytest.fixture
def no_db(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    reads: list[Any] = []
    run = BusinessClock(run_id=RUN, offset_days=0, last_day=D8, is_current=True)
    monkeypatch.setattr(t, "current_run", lambda _s: run)

    def read_drift(_s: Any, run_id: str, days: Any) -> tuple[q.DriftFact, ...]:
        reads.append((run_id, days))
        return (drift(D7, 100, 2),)

    def open_alerts(_s: Any, r: BusinessClock) -> list[NetworkAlert]:
        reads.append(r.run_id)
        return LINKED

    monkeypatch.setattr(t, "read_drift", read_drift)
    monkeypatch.setattr(t, "open_network_alerts", open_alerts)
    return reads


def test_the_tool_reads_the_played_days_and_the_runs_open_alerts(
    no_db: list[Any],
) -> None:
    out = t.get_aml_drift_and_network_overview(NO_DB, calendar_mode="file")
    assert out["status"] == "ok", out
    assert no_db == [(RUN, (D7, D8)), RUN]
    DriftNetworkData.model_validate(out["data"])
    assert out["meta"]["available_date_range"] == {
        "start_date": "2022-09-07",
        "end_date": "2022-09-08",
    }


def test_no_run_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(t, "current_run", lambda _s: None)
    out = t.get_aml_drift_and_network_overview(NO_DB)
    assert out["status"] == "empty"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"calendar_mode": "File"},
        {"start_date": "2022/09/07"},
        {"end_date": "2022-02-30"},
        {"start_date": "2022-09-08", "end_date": "2022-09-07"},
        {"top_clusters": 0},
        {"top_clusters": TOP_CLUSTERS_MAX + 1},
        {"top_clusters": True},
        {"top_clusters": "5"},
    ],
)
def test_a_bad_argument_is_an_error_before_any_read(kwargs: dict[str, Any]) -> None:
    out = t.get_aml_drift_and_network_overview(NO_DB, **kwargs)
    assert out["status"] == "error"
    RefusalData.model_validate(out["data"])


def test_the_top_clusters_error_names_the_argument() -> None:
    out = t.get_aml_drift_and_network_overview(NO_DB, top_clusters=11)
    assert "top_clusters" in out["data"]["error"]


def test_a_date_error_comes_before_a_top_clusters_error() -> None:
    out = t.get_aml_drift_and_network_overview(NO_DB, start_date="nope", top_clusters=0)
    assert "start_date" in out["data"]["error"]


# ---- the statement ----------------------------------------------------------------------


def test_the_drift_statement_reads_the_runs_days() -> None:
    sql = str(
        q.drift_stmt(RUN, [D7, D8]).compile(
            dialect=create_engine("postgresql+psycopg://").dialect,
            compile_kwargs={"literal_binds": True},
        )
    )
    assert "FROM drift_report" in sql
    assert "drift_report.run_id = 'run-now'" in sql
    assert "'2022-09-07 00:00:00'" in sql and "'2022-09-08 00:00:00'" in sql
    assert "ORDER BY drift_report.window_start" in sql
