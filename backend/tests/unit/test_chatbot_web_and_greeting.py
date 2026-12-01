"""Tests for relaxed greeting/capability responses and banking internet search fallback."""

from datetime import date

import pytest

from app.api.routes.chat import routing_catalog
from app.chatbot import mock_tools, rules_page, tools_web
from app.chatbot.tools_knowledge import list_aml_rules
from ekyc.agent.copilot.guardrails import input_guardrail, is_greeting_or_help
from ekyc.agent.copilot.orchestrator import converse
from ekyc.agent.llm import DisabledLLM
from ekyc.contracts.chatbot import WebSearchHit
from ekyc.contracts.chatbot_api import ChatRequest


@pytest.mark.parametrize(
    "query",
    [
        "Xin chào",
        "chào bạn!",
        "hello",
        "bạn có thể trả lời về những gì",
        "bạn có thể giúp được những gì cho người dùng",
        "bạn giúp được gì cho tôi?",
        "Bạn làm được gì?",
        "Cảm ơn bạn",
    ],
)
def test_greeting_and_help_pass_guardrail_and_return_ok(query: str) -> None:
    guard = input_guardrail(query, last_day=date(2026, 11, 30))
    assert guard["allowed"] is True
    assert is_greeting_or_help(query) is True

    reply, _, _ = converse(
        ChatRequest(session_id="greet-1", query=query),
        llm=DisabledLLM(),
        tools=mock_tools.MOCK_TOOL_REGISTRY,
        last_days={"business": date(2026, 11, 30), "file": date(2022, 9, 10)},
        catalog=routing_catalog(),
    )
    assert reply.status == "ok"
    assert reply.tools_called == []
    assert "AML Reviewer Copilot" in reply.answer_markdown


def test_general_banking_question_routes_to_web_search_with_clickable_citations() -> (
    None
):
    query = "cách để nạp tiền và chuyển tiền trong ngân hàng"
    guard = input_guardrail(query, last_day=date(2026, 11, 30))
    assert guard["allowed"] is True
    assert guard["category"] == "ALLOWED_BANKING_AML_KNOWLEDGE"

    reply, _, _ = converse(
        ChatRequest(session_id="bank-1", query=query),
        llm=DisabledLLM(),
        tools=mock_tools.MOCK_TOOL_REGISTRY,
        last_days={"business": date(2026, 11, 30), "file": date(2022, 9, 10)},
        catalog=routing_catalog(),
    )
    assert reply.status == "ok"
    assert [c.name for c in reply.tools_called] == ["search_banking_web"]
    assert any(c.reference.startswith("https://") for c in reply.citations)


def test_unknown_banking_term_falls_back_from_glossary_to_web_search() -> None:
    query = "Giải thích quy trình chuyển khoản Napas 24/7 là gì"
    reply, _, _ = converse(
        ChatRequest(session_id="bank-2", query=query),
        llm=DisabledLLM(),
        tools=mock_tools.MOCK_TOOL_REGISTRY,
        last_days={"business": date(2026, 11, 30), "file": date(2022, 9, 10)},
        catalog=routing_catalog(),
    )
    assert reply.status == "ok"
    called = [c.name for c in reply.tools_called]
    assert called == ["lookup_banking_term", "search_banking_web"]
    assert reply.tools_called[0].status == "not_found"
    assert reply.tools_called[1].status == "ok"


def test_search_banking_web_blocks_pii_locally(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    called = False

    def _boom(_query: str, _limit: int) -> tuple[list[WebSearchHit], str]:
        nonlocal called
        called = True
        return [], "web:test"

    monkeypatch.setattr(tools_web, "_fetch_web", _boom)
    out = tools_web.search_banking_web("Chuyển tiền cho user@example.com")
    assert out["status"] == "error"
    assert out["data"]["error"] == "PII_BLOCKED"
    assert called is False


def test_search_banking_web_formats_hits_and_handles_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        tools_web,
        "_fetch_web",
        lambda _q, _limit: (
            [
                WebSearchHit(
                    title="Chuyển khoản ngân hàng",
                    snippet="Hướng dẫn nạp và chuyển tiền qua Napas 24/7.",
                    url="https://vi.wikipedia.org/?curid=123",
                    source_domain="vi.wikipedia.org",
                )
            ],
            "web:vi.wikipedia",
        ),
    )
    ok = tools_web.search_banking_web("cách chuyển khoản ngân hàng")
    assert ok["status"] == "ok"
    assert ok["data"]["total_results"] == 1
    assert ok["data"]["results"][0]["url"] == "https://vi.wikipedia.org/?curid=123"

    monkeypatch.setattr(
        tools_web,
        "_fetch_web",
        lambda _q, _limit: ([], "web:unavailable"),
    )
    empty = tools_web.search_banking_web("cách chuyển khoản ngân hàng")
    assert empty["status"] == "empty"


def test_aml_rules_html_page_has_anchor_for_every_system_rule() -> None:
    page = rules_page.render_aml_rules_html()
    assert "<!DOCTYPE html>" in page
    assert "Danh mục Quy chuẩn & Luật AML hệ thống" in page
    for row in list_aml_rules("all")["data"]["rules"]:
        rule_id = row["rule_id"]
        assert f'id="{rule_id}"' in page
        assert f'href="#{rule_id}"' in page
