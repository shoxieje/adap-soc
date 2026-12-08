"""Unit tests for the compact LLM-off keyword fallback and template renderer."""

from datetime import date

import pytest

from app.chatbot.legal_corpus import load_corpus
from app.chatbot.tools_knowledge import glossary, list_aml_rules
from ekyc.agent.assistant.catalog import AssistantCatalog, LegalSource
from ekyc.agent.assistant.fallback import (
    CAPABILITY_LINE,
    plan_fallback,
    render_fallback_answer,
)
from ekyc.agent.assistant.memory import ConversationMemory
from ekyc.agent.guardrails.numbers import ungrounded_numbers
from ekyc.agent.guardrails.pii import contains_pii
from ekyc.contracts.chatbot import CalendarMode, ToolResponse
from tests.chatbot_fakes import FAKE_TOOL_REGISTRY

LAST_DAYS: dict[CalendarMode, date] = {
    "file": date(2022, 9, 10),
    "business": date(2026, 11, 29),
}
FIRST_FILE_DAY = date(2022, 9, 7)


def _catalog() -> AssistantCatalog:
    terms = glossary()
    glossary_names = {
        alias: term.term_vi
        for term in terms
        for alias in (term.term_vi, *term.aliases, term.term_en)
        if alias.strip()
    }
    short = {
        "LPCRT_2022": ("Luật PCRT",),
        "TT27_2025": ("Thông tư 27", "TT 27"),
        "QD11_2023": ("Quyết định 11", "QĐ 11"),
    }
    return AssistantCatalog(
        rule_ids=tuple(row["rule_id"] for row in list_aml_rules()["data"]["rules"]),
        glossary_aliases=tuple(sorted(glossary_names, key=lambda a: (-len(a), a))),
        glossary_names=glossary_names,
        legal_documents=tuple(
            LegalSource(
                doc.doc_id,
                doc.url,
                (doc.doc_id, doc.doc_number, doc.title, *short.get(doc.doc_id, ())),
            )
            for doc in load_corpus().documents
        ),
    )


@pytest.mark.parametrize(
    ("query", "expected_tool"),
    [
        ("Giải thích quy chuẩn RAPID_FAN_OUT", "get_aml_rule_detail"),
        ("Trích Điều 28 khoản 2 Luật PCRT", "get_legal_article"),
        ("TT27_2025/D9/K1/Pa", "get_legal_article"),
        ("Hệ thống có những văn bản pháp luật nào?", "list_legal_documents"),
        ("Tìm điều khoản về chia nhỏ giao dịch", "search_legal_articles"),
        (
            "Tổ chức phải giữ hồ sơ bao lâu sau khi đóng tài khoản?",
            "search_legal_articles",
        ),
        ("How many accounts did the reviewer lock yesterday?", "get_aml_summary"),
        ("Hôm qua chuyên viên đã quyết định khóa bao nhiêu hồ sơ?", "get_aml_summary"),
        ("Liệt kê toàn bộ quy chuẩn AML", "list_aml_rules"),
        ("What AML rule categories and rules exist in this system?", "list_aml_rules"),
        (
            "Is ZX73 listed as an AML rule code?",
            "get_aml_rule_detail",
        ),
        (
            "Có ghi nhận cảnh báo CHECK_ERROR vào 2022-09-09 không?",
            "get_aml_summary",
        ),
        (
            "Xếp hạng quy tắc tốc độ và mã lý do SHAP từ 2022-09-07 đến 2022-09-10.",
            "get_top_flagged_rules",
        ),
        ("Tổng số cảnh báo của phiên replay vào ngày 2022-09-08?", "get_aml_summary"),
        ("Xem diễn biến cảnh báo giữa 2022-09-07 và 2022-09-10.", "get_aml_trends"),
        (
            "Liệt kê mỗi ngày có bao nhiêu cảnh báo của luật PASS_THROUGH.",
            "get_aml_trends",
        ),
        ("Luật tốc độ nào xuất hiện nhiều nhất?", "get_top_flagged_rules"),
        (
            "Phân bổ theo kênh thanh toán và tiền tệ ngày 2022-09-08",
            "get_channel_and_currency_breakdown",
        ),
        (
            "Mô hình AML có drift PSI và cụm mạng lưới nào mở?",
            "get_aml_drift_and_network_overview",
        ),
        ("Smurfing là gì trong AML?", "lookup_banking_term"),
        (
            "Could you explain layering in plain language for the reviewer handover?",
            "lookup_banking_term",
        ),
        (
            "Tìm điều khoản pháp luật về bảo mật thông tin báo cáo.",
            "search_legal_articles",
        ),
        (
            "For the audit, can this scoring model automatically close a case? Explain T1.",
            "get_aml_rule_detail",
        ),
    ],
)
def test_fallback_maps_domain_queries_to_expected_tool(
    query: str, expected_tool: str
) -> None:
    calls = plan_fallback(
        query,
        last_days=LAST_DAYS,
        first_file_day=FIRST_FILE_DAY,
        catalog=_catalog(),
    )
    assert isinstance(calls, list)
    assert 1 <= len(calls) <= 2
    assert any(c.name == expected_tool for c in calls), calls


def test_fallback_returns_empty_plan_for_greeting_or_capability_question() -> None:
    cat = _catalog()
    assert (
        plan_fallback(
            "Xin chào!",
            last_days=LAST_DAYS,
            first_file_day=FIRST_FILE_DAY,
            catalog=cat,
        )
        == []
    )
    assert (
        plan_fallback(
            "Bạn làm được gì?",
            last_days=LAST_DAYS,
            first_file_day=FIRST_FILE_DAY,
            catalog=cat,
        )
        == []
    )
    assert "AML" in CAPABILITY_LINE
    assert ungrounded_numbers(CAPABILITY_LINE, []) == []


def test_fallback_renderer_produces_grounded_pii_free_prose_for_every_tool() -> None:
    samples = [
        (
            "get_aml_summary",
            {
                "start_date": "2022-09-08",
                "end_date": "2022-09-08",
                "calendar_mode": "file",
            },
        ),
        (
            "get_aml_trends",
            {
                "start_date": "2022-09-07",
                "end_date": "2022-09-10",
                "calendar_mode": "file",
            },
        ),
        (
            "get_top_flagged_rules",
            {
                "start_date": "2022-09-07",
                "end_date": "2022-09-10",
                "calendar_mode": "file",
            },
        ),
        (
            "get_channel_and_currency_breakdown",
            {
                "start_date": "2022-09-08",
                "end_date": "2022-09-08",
                "calendar_mode": "file",
            },
        ),
        (
            "get_aml_drift_and_network_overview",
            {
                "start_date": "2022-09-07",
                "end_date": "2022-09-10",
                "calendar_mode": "file",
            },
        ),
        ("list_aml_rules", {}),
        ("get_aml_rule_detail", {"rule_id": "PASS_THROUGH"}),
        ("lookup_banking_term", {"term": "smurfing"}),
        ("get_legal_article", {"ref": "LPCRT_2022/D28/K2"}),
        ("search_legal_articles", {"query": "chia nhỏ"}),
        ("list_legal_documents", {}),
    ]
    for name, kwargs in samples:
        raw = FAKE_TOOL_REGISTRY[name](**kwargs)
        resp = ToolResponse.model_validate(raw)
        rendered = render_fallback_answer([(name, resp)])
        assert rendered.strip(), name
        assert not contains_pii(rendered), (name, rendered)
        assert (
            ungrounded_numbers(rendered, [{"tool_name": name, "result": raw}]) == []
        ), (name, rendered)


def test_fallback_names_the_legal_provision_and_its_location() -> None:
    article = ToolResponse.model_validate(
        FAKE_TOOL_REGISTRY["get_legal_article"](ref="LPCRT_2022/D37/K2")
    )
    outline = ToolResponse.model_validate(
        FAKE_TOOL_REGISTRY["get_legal_outline"](doc_id="LPCRT_2022")
    )
    rendered = render_fallback_answer(
        [("get_legal_outline", outline), ("get_legal_article", article)]
    )
    assert all(
        label in rendered
        for label in ("Điều 37 khoản 2 Luật PCRT", "Chương II", "Mục 2")
    )
    assert "LPCRT_2022/" not in rendered


def test_fallback_trend_names_daily_counts_in_english() -> None:
    trends = ToolResponse.model_validate(
        FAKE_TOOL_REGISTRY["get_aml_trends"](
            start_date="2022-09-07", end_date="2022-09-08", calendar_mode="file"
        )
    )
    rendered = render_fallback_answer(
        [("get_aml_trends", trends)], query="Show the day-by-day AML pattern."
    )
    assert "Daily alert counts" in rendered
    assert "2022-09-07" in rendered and "148" in rendered
    assert "2022-09-08" in rendered and "164" in rendered


def test_date_uses_file_calendar_when_only_its_window_covers_the_day() -> None:
    calls = plan_fallback(
        "How many alerts on 8 September 2022?",
        last_days={"file": date(2022, 9, 10), "business": date(2022, 9, 20)},
        first_file_day=FIRST_FILE_DAY,
        catalog=_catalog(),
    )
    assert isinstance(calls, list)
    assert calls[0].arguments == {
        "calendar_mode": "file",
        "start_date": "2022-09-08",
        "end_date": "2022-09-08",
    }


def test_a_reporting_date_label_does_not_specify_a_replay_period() -> None:
    calls = plan_fallback(
        "Summarize AML alerts and include the reporting date in the review notes.",
        last_days=LAST_DAYS,
        first_file_day=FIRST_FILE_DAY,
        catalog=_catalog(),
    )
    assert isinstance(calls, list)
    assert calls[0].name == "get_aml_summary"
    assert calls[0].arguments == {
        "calendar_mode": "business",
        "start_date": "2026-11-29",
        "end_date": "2026-11-29",
    }


@pytest.mark.parametrize(
    "query", ["Còn ngày hôm sau?", "Hôm sau thì sao?", "And the following day?"]
)
def test_next_replay_day_uses_the_previous_turns_date(query: str) -> None:
    prior = ConversationMemory().append(
        user_text="Có bao nhiêu cảnh báo vào 07/09/2022?",
        assistant_text="Có 148 cảnh báo.",
    )
    calls = plan_fallback(query, LAST_DAYS, FIRST_FILE_DAY, _catalog(), memory=prior)
    assert isinstance(calls, list)
    assert calls[0].name == "get_aml_summary"
    assert calls[0].arguments == {
        "calendar_mode": "file",
        "start_date": "2022-09-08",
        "end_date": "2022-09-08",
    }


@pytest.mark.parametrize(
    "query",
    ["Đếm cảnh báo trong toàn bộ replay.", "How many alerts across the whole replay?"],
)
def test_whole_replay_selects_the_full_window(query: str) -> None:
    calls = plan_fallback(query, LAST_DAYS, FIRST_FILE_DAY, _catalog())
    assert isinstance(calls, list)
    assert calls[0].name == "get_aml_summary"
    assert calls[0].arguments["start_date"] == "2026-11-26"
    assert calls[0].arguments["end_date"] == "2026-11-29"
