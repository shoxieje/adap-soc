"""`get_top_flagged_rules`: the velocity rules and SHAP reasons the alerts carry. No database."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, cast

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session

from app.chatbot import _analytics_sql as q
from app.chatbot import tools_analytics as t
from app.chatbot._common import ClockSnapshot, DayWindow, resolve_window
from app.chatbot.tools_knowledge import list_aml_rules
from app.models import BusinessClock
from ekyc.contracts.alert import (
    AlertExplanation,
    FeatureContribution,
    TransactionExplanation,
)
from ekyc.contracts.chatbot import (
    SHARE_DECIMALS,
    TOP_K_RULES_MAX,
    RefusalData,
    ToolResponse,
    TopRulesData,
)
from ekyc.risk.aml.fx import cached_fx, to_usd
from ekyc.risk.aml.labels import LABELS
from ekyc.risk.replay.clock import REPLAY_DAYS

RUN = "run-now"
D7, D8, D9, D10 = REPLAY_DAYS
FX = cached_fx()


def window(start: date = D7, end: date = D10) -> DayWindow:
    clock = ClockSnapshot(
        run_id=RUN, offset_days=0, last_day=D9, replay_days=REPLAY_DAYS
    )
    found = resolve_window(
        clock, start.isoformat(), end.isoformat(), calendar_mode="file", source="x"
    )
    assert isinstance(found, DayWindow)
    return found


def alert(
    alert_id: str,
    day: date = D7,
    *,
    rules: tuple[str, ...] = (),
    score: float | None = 0.5,
    flag: str | None = None,
) -> q.AlertFact:
    return q.AlertFact(
        alert_id=alert_id,
        account_id=f"acct-{alert_id}",
        file_day=day,
        flag=flag,
        score=None if flag == "CHECK_ERROR" else score,
        threshold=0.05,
        model_version="aml-1/r02",
        rule_hits=rules,
        txn_count=1,
        review_status="open",
        outcome=None,
    )


def txn(alert_id: str, amount: str, currency: str = "US Dollar") -> q.TxnFact:
    return q.TxnFact(
        alert_id=alert_id,
        payment_format="ACH",
        currency=currency,
        amount_paid=Decimal(amount),
    )


def explained(*terms: tuple[str, float | None, float]) -> AlertExplanation:
    return AlertExplanation(
        model_version="aml-1/r02",
        items=[
            TransactionExplanation(
                transaction_id="1",
                score=0.5,
                contributions=[
                    FeatureContribution(feature=f, value=v, shap=s) for f, v, s in terms
                ],
            )
        ],
    )


def facts(alerts: tuple[q.AlertFact, ...], txns: tuple[q.TxnFact, ...] = ()) -> q.Facts:
    return q.Facts(alerts=alerts, txns=txns, days=())


def rank(
    f: q.Facts,
    explanations: dict[str, AlertExplanation | None] | None = None,
    *,
    top_k: int = 5,
) -> ToolResponse:
    return t.rank_rules(window(), f, explanations, top_k=top_k, fx=FX, fx_hash="f" * 64)


def data(answer: ToolResponse) -> TopRulesData:
    assert answer.status == "ok", answer
    return TopRulesData.model_validate(answer.data)


# ---- velocity rules ---------------------------------------------------------------------


def test_rules_rank_by_the_alerts_that_hit_them() -> None:
    f = facts(
        (
            alert("a", rules=("BURST_OUT",)),
            alert("b", rules=("BURST_OUT", "RAPID_FAN_OUT")),
            alert("c", D8, rules=("BURST_OUT",)),
            alert("d"),
        )
    )
    out = data(rank(f))
    assert out.total_alerts_analyzed == 4
    assert [(r.rule_id, r.alert_count) for r in out.velocity_rules_ranking] == [
        ("BURST_OUT", 3),
        ("RAPID_FAN_OUT", 1),
    ]


def test_overlapping_rules_each_count_the_alert_over_every_alert() -> None:
    f = facts(
        (
            alert("a", rules=("BURST_OUT", "RAPID_FAN_OUT")),
            alert("b", rules=("BURST_OUT", "RAPID_FAN_OUT")),
            alert("c"),
        )
    )
    shares = [r.share_of_alerts_pct for r in data(rank(f)).velocity_rules_ranking]
    assert shares == [round(2 / 3 * 100, SHARE_DECIMALS)] * 2  # adds up past 100


def test_no_alert_ranks_nothing() -> None:
    out = data(rank(facts(()), {}))
    assert out.total_alerts_analyzed == 0
    assert out.velocity_rules_ranking == []
    assert out.shap_reasons_ranking == []


def test_a_rule_row_has_the_labels_name_its_scores_and_its_alerts_money() -> None:
    f = facts(
        (
            alert("a", rules=("PASS_THROUGH",), score=0.2),
            alert("b", rules=("PASS_THROUGH",), score=0.6),
            alert("c", flag="CHECK_ERROR", rules=("PASS_THROUGH",)),
            alert("d", score=0.9),
        ),
        (txn("a", "10"), txn("a", "20", "Euro"), txn("b", "5"), txn("d", "1000")),
    )
    row = data(rank(f)).velocity_rules_ranking[0]
    assert row.label_vi == LABELS["PASS_THROUGH"].label
    assert row.alert_count == 3
    assert row.avg_score == pytest.approx(0.4)
    usd = sum(
        (
            to_usd(Decimal(a), c, FX)
            for a, c in [("10", "US Dollar"), ("20", "Euro"), ("5", "US Dollar")]
        ),
        Decimal("0.00"),
    )
    assert row.flagged_volume_usd_estimate_fx_v1 == format(usd, "f")


def test_an_unpriced_currency_is_an_error() -> None:
    f = facts((alert("a", rules=("BURST_OUT",)),), (txn("a", "1", "Doubloon"),))
    answer = rank(f)
    assert answer.status == "error"
    RefusalData.model_validate(answer.data)


# ---- SHAP reasons -----------------------------------------------------------------------

EXPLAINED = facts(
    (
        alert("a", rules=("RAPID_FAN_OUT",)),
        alert("b"),
        alert("c", flag="CHECK_ERROR"),
    )
)
EXPLANATIONS: dict[str, AlertExplanation | None] = {
    "a": explained(
        ("from_fan_out", 12, 0.5),
        ("to_fan_out", 3, 0.2),  # the same reason code: merged into one, counted once
        ("from_n_txns", 40, -0.3),  # lowers the score: not counted
        ("RAPID_FAN_OUT", 1, 0.4),  # the rule's own reason: not a SHAP reason here
    ),
    "b": explained(("from_fan_out", 2, 0.1), ("amount_usd_equiv", None, 0.05)),
    "c": None,
}


def test_reasons_count_once_an_alert_and_only_when_they_raise_the_score() -> None:
    out = data(rank(EXPLAINED, EXPLANATIONS))
    rows = {r.reason_code: r for r in out.shap_reasons_ranking}
    assert set(rows) == {"FAN_OUT_COUNTERPARTIES", "AMOUNT_THIS_TXN"}
    fan = rows["FAN_OUT_COUNTERPARTIES"]
    assert fan.alert_count == 2
    assert fan.avg_positive_shap == pytest.approx((0.7 + 0.1) / 2)
    assert fan.share_of_alerts_pct == round(2 / 3 * 100, SHARE_DECIMALS)
    assert fan.group == "counterparty"
    assert [r.reason_code for r in out.shap_reasons_ranking][
        0
    ] == "FAN_OUT_COUNTERPARTIES"


def test_a_reason_row_is_named_as_the_rule_catalog_names_it() -> None:
    names = {
        r["rule_id"]: r["name_vi"]
        for r in list_aml_rules("model_reason")["data"]["rules"]
    }
    for row in data(rank(EXPLAINED, EXPLANATIONS)).shap_reasons_ranking:
        assert row.label_vi == names[row.reason_code]


def test_alerts_with_no_explanation_are_skipped_and_said() -> None:
    answer = rank(EXPLAINED, EXPLANATIONS)
    data(answer)
    assert answer.meta.note is not None
    assert "1" in answer.meta.note and "CHECK_ERROR" in answer.meta.note


def test_every_explained_alert_gives_no_note() -> None:
    f = facts((alert("b"),))
    answer = rank(f, {"b": EXPLANATIONS["b"]})
    assert answer.meta.note is None


def test_a_column_with_no_label_is_an_error_not_a_crash() -> None:
    answer = rank(facts((alert("a"),)), {"a": explained(("mystery_column", 1, 0.3))})
    assert answer.status == "error"
    assert "mystery_column" in RefusalData.model_validate(answer.data).error


def test_without_reasons_the_reason_list_is_empty() -> None:
    out = data(rank(EXPLAINED, None))
    assert out.shap_reasons_ranking == []
    assert out.velocity_rules_ranking[0].rule_id == "RAPID_FAN_OUT"


def test_top_k_cuts_both_lists() -> None:
    f = facts((alert("a", rules=("BURST_OUT", "RAPID_FAN_OUT")), alert("b")))
    out = data(rank(f, {"a": None, "b": EXPLANATIONS["b"]}, top_k=1))
    assert len(out.velocity_rules_ranking) == 1
    assert len(out.shap_reasons_ranking) == 1


def test_the_meta_says_the_usd_figures_are_estimates() -> None:
    meta = rank(facts((alert("a", rules=("BURST_OUT",)),))).meta
    assert (meta.usd_basis, meta.fx_version, meta.fx_sha256) == (
        "estimate",
        "fx_v1",
        "f" * 64,
    )


# ---- the query --------------------------------------------------------------------------

PG = create_engine(
    "postgresql+psycopg://"
).dialect  # compiles only, connects to nothing


def test_the_explanation_query_reads_the_current_run_and_the_days_asked() -> None:
    text = str(
        q.explanations_stmt(RUN, (D7, D8)).compile(
            dialect=PG, compile_kwargs={"literal_binds": True}
        )
    )
    assert "alert.run_id = 'run-now'" in text
    assert "'2022-09-07 00:00:00'" in text and "'2022-09-08 00:00:00'" in text
    assert "alert.explanation" in text
    assert not re.search(r"alert\.transactions\b", text)


# ---- the tool ---------------------------------------------------------------------------


class _NoSession:
    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"session.{name} used")


NO_DB = cast(Session, _NoSession())


@pytest.fixture
def no_db(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    reads: list[str] = []
    run = BusinessClock(run_id=RUN, offset_days=0, last_day=D9, is_current=True)
    monkeypatch.setattr(t, "current_run", lambda _s: run)

    def read_facts(_s: Any, _run: str, _days: Any, _until: datetime) -> q.Facts:
        reads.append("facts")
        return EXPLAINED

    def read_explanations(_s: Any, _run: str, _days: Any) -> dict[str, Any]:
        reads.append("explanations")
        return EXPLANATIONS

    monkeypatch.setattr(t, "read_facts", read_facts)
    monkeypatch.setattr(t, "bank_has_rows", lambda _s, _d, _u: True)  # bank loaded
    monkeypatch.setattr(t, "read_explanations", read_explanations)
    return reads


def test_the_tool_answers_the_contract(no_db: list[str]) -> None:
    out = t.get_top_flagged_rules(NO_DB, start_date="2022-09-07", end_date="2022-09-09")
    assert out["status"] == "ok"
    ToolResponse.model_validate(out)
    TopRulesData.model_validate(out["data"])
    assert no_db == ["facts", "explanations"]


def test_without_reasons_no_explanation_is_read(no_db: list[str]) -> None:
    out = t.get_top_flagged_rules(
        NO_DB,
        start_date="2022-09-07",
        end_date="2022-09-09",
        include_shap_reasons=False,
    )
    assert out["status"] == "ok"
    assert no_db == ["facts"]


@pytest.mark.parametrize("top_k", [0, TOP_K_RULES_MAX + 1, True, "5", 2.0, None])
def test_a_bad_top_k_is_an_error_before_any_read(
    no_db: list[str], top_k: object
) -> None:
    out = t.get_top_flagged_rules(
        NO_DB, start_date="2022-09-07", end_date="2022-09-09", top_k=top_k
    )
    assert out["status"] == "error"
    assert "top_k" in RefusalData.model_validate(out["data"]).error
    assert no_db == []


@pytest.mark.parametrize("flag", [1, "yes", None])
def test_include_shap_reasons_must_be_a_bool(no_db: list[str], flag: object) -> None:
    out = t.get_top_flagged_rules(
        NO_DB, start_date="2022-09-07", end_date="2022-09-09", include_shap_reasons=flag
    )
    assert out["status"] == "error"
    assert no_db == []


@pytest.mark.usefixtures("no_db")
def test_the_top_k_bounds_are_allowed() -> None:
    for k in (1, TOP_K_RULES_MAX):
        out = t.get_top_flagged_rules(
            NO_DB, start_date="2022-09-07", end_date="2022-09-09", top_k=k
        )
        assert out["status"] == "ok"


@pytest.mark.usefixtures("no_db")
def test_choices_and_dates_are_checked_before_top_k() -> None:
    out = t.get_top_flagged_rules(
        NO_DB,
        start_date="2022-09-07",
        end_date="2022-09-09",
        calendar_mode="lunar",
        top_k=0,
    )
    assert "calendar_mode" in out["data"]["error"]
    out = t.get_top_flagged_rules(
        NO_DB, start_date="nope", end_date="2022-09-09", top_k=0
    )
    assert "start_date" in out["data"]["error"]
