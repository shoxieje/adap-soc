"""The chat route's pure parts: the routing catalog it builds and the replay days it reads.
The route itself runs on Postgres (`tests/integration/test_chatbot.py`)."""

from uuid import uuid4

import pytest
from sqlmodel import Session

from app.api.routes import chat


def test_catalog_supplies_explicit_filters_and_real_glossary() -> None:
    from datetime import date

    from ekyc.agent.copilot.router import plan_tools
    from ekyc.contracts.chatbot import TOP_K_BREAKDOWN_MAX, TOP_K_RULES_MAX

    catalog = chat.routing_catalog()
    assert len(catalog.rule_ids) == 33
    assert len(catalog.term_names) == 32
    today = date(2022, 9, 8)

    def plan(query: str, category: str) -> dict[str, dict[str, object]]:
        return dict(
            plan_tools(query, "ALLOWED_" + category, "file", [], today, catalog).calls
        )

    summary = plan(
        "tong hop canh bao aml dang tham dinh wire bang euro", "DAILY_SUMMARY"
    )["get_aml_summary"]
    assert (
        summary["review_status"],
        summary["payment_format"],
        summary["currency"],
    ) == ("in_review", "Wire", "Euro")
    assert (
        "review_status"
        not in plan("tong hop canh bao aml", "DAILY_SUMMARY")["get_aml_summary"]
    )
    assert (
        "currency"
        not in plan("tong hop canh bao aml", "DAILY_SUMMARY")["get_aml_summary"]
    )
    assert (
        "currency"
        not in plan("tong hop canh bao aml kenh bitcoin", "DAILY_SUMMARY")[
            "get_aml_summary"
        ]
    )
    assert (
        plan("tong hop canh bao aml bang bitcoin", "DAILY_SUMMARY")["get_aml_summary"][
            "currency"
        ]
        == "Bitcoin"
    )
    assert (
        "top_k"
        not in plan("top 3.5 quy chuan", "RULE_EXPLANATION")["get_top_flagged_rules"]
    )
    for text, dimension in (
        ("kenh", "payment_format"),
        ("tien te", "currency"),
        ("kenh va tien te", "both"),
    ):
        breakdown = plan(f"top 90 theo {text}", "CHANNEL_CURRENCY")[
            "get_channel_and_currency_breakdown"
        ]
        assert (breakdown["breakdown_by"], breakdown["top_k"]) == (
            dimension,
            TOP_K_BREAKDOWN_MAX,
        )
    assert (
        plan("top 99 quy chuan", "RULE_EXPLANATION")["get_top_flagged_rules"]["top_k"]
        == TOP_K_RULES_MAX
    )
    assert (
        plan("dieu 28 noi gi", "BANKING_AML_KNOWLEDGE")["lookup_banking_term"]["term"]
        == "dieu 28"
    )
    assert (
        plan("27/2025/tt-nhnn noi gi", "BANKING_AML_KNOWLEDGE")["lookup_banking_term"][
            "term"
        ]
        == "27/2025/tt-nhnn"
    )


def test_latest_replay_days_follow_the_current_clock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import date

    from app.chatbot._common import ClockSnapshot
    from ekyc.agent.copilot.router import ConversationMemory, prepare_query

    file_day = date(2022, 9, 9)
    clock = ClockSnapshot(
        run_id=str(uuid4()), offset_days=10, last_day=file_day, replay_days=(file_day,)
    )
    monkeypatch.setattr(chat, "snapshot_from_session", lambda _session: clock)
    with Session() as session:
        last_days, first_file_day = chat._replay_dates(session)
    assert last_days == {"file": file_day, "business": date(2022, 9, 19)}
    assert first_file_day == file_day
    _, calendar, _ = prepare_query(
        "Tóm tắt AML ngày 2022-09-09",
        last_days,
        ConversationMemory(),
        chat.routing_catalog(),
        first_file_day,
    )
    assert calendar == "file"
    _, calendar, _ = prepare_query(
        "Tóm tắt AML theo lịch nghiệp vụ 2022-09-09",
        last_days,
        ConversationMemory(),
        chat.routing_catalog(),
        first_file_day,
    )
    assert calendar == "business"
