"""`app.chatbot.registry`: every tool of the contract; an analytics call reads in its own
session, closed when the call returns; any failure is the orchestrator's `TOOL_UNAVAILABLE`
answer. No database."""

import inspect
from typing import Any, cast

import pytest
from sqlalchemy.exc import OperationalError
from sqlmodel import Session

from app.chatbot import registry as r
from app.chatbot import tools_analytics, tools_knowledge, tools_legal
from ekyc.contracts.chatbot import TOOL_MODELS, RefusalData, ToolResponse
from ekyc.contracts.chatbot_api import validate_tool_output

ANALYTICS = (
    "get_aml_summary",
    "get_aml_trends",
    "get_top_flagged_rules",
    "get_channel_and_currency_breakdown",
    "get_aml_drift_and_network_overview",
)
LEGAL = ("get_legal_article", "search_legal_articles", "list_legal_documents")


class FakeSession:
    """Records whether it was opened and closed."""

    def __init__(self, log: list[str]) -> None:
        self.log = log

    def __enter__(self) -> FakeSession:
        self.log.append("opened")
        return self

    def __exit__(self, *_exc: object) -> None:
        self.log.append("closed")


def _opener(log: list[str]) -> Any:
    return lambda: cast(Session, FakeSession(log))


def _no_session() -> Session:
    raise AssertionError("a session was opened")


def test_the_registry_has_every_tool_of_the_contract() -> None:
    assert set(r.build_tool_registry(_no_session)) == set(TOOL_MODELS)


@pytest.mark.parametrize("name", ANALYTICS)
def test_an_analytics_call_reads_in_its_own_session_closed_after(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    log: list[str] = []
    seen: list[Any] = []

    def tool(s: Session, **kwargs: Any) -> dict[str, Any]:
        log.append("read")
        seen.append((type(s), kwargs))
        return {"status": "ok"}

    monkeypatch.setitem(r.ANALYTICS_TOOLS, name, tool)
    tools = r.build_tool_registry(_opener(log))
    assert log == []  # building opens nothing
    assert tools[name](start_date="2022-09-07") == {"status": "ok"}
    assert log == ["opened", "read", "closed"]
    assert seen == [(FakeSession, {"start_date": "2022-09-07"})]


@pytest.mark.parametrize("name", ["get_aml_rule_detail", *LEGAL])
def test_a_knowledge_or_legal_tool_opens_no_session(name: str) -> None:
    args = {
        "get_aml_rule_detail": {"rule_id": "PASS_THROUGH"},
        "get_legal_article": {"ref": "LPCRT_2022/D28"},
        "search_legal_articles": {"query": "chia nhỏ"},
        "list_legal_documents": {},
    }[name]
    assert r.build_tool_registry(_no_session)[name](**args)["status"] == "ok"


def test_the_tools_are_the_real_ones() -> None:
    for name in ANALYTICS:
        assert r.ANALYTICS_TOOLS[name] is getattr(tools_analytics, name)
    for name in LEGAL:
        assert r.LEGAL_TOOLS[name] is getattr(tools_legal, name)
    via = r.build_tool_registry(_no_session)["get_aml_rule_detail"](
        rule_id="PASS_THROUGH"
    )
    direct = tools_knowledge.get_aml_rule_detail(rule_id="PASS_THROUGH")
    via["meta"]["latency_ms"] = direct["meta"]["latency_ms"] = 0
    assert via == direct


@pytest.mark.parametrize(
    "error",
    [
        OperationalError("SELECT 1", {}, Exception("server closed the connection")),
        RuntimeError("boom"),
        ZeroDivisionError(),
    ],
)
def test_any_failure_is_tool_unavailable_and_the_session_is_closed(
    error: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    log: list[str] = []

    def broken(_s: Session, **_kw: Any) -> dict[str, Any]:
        raise error

    monkeypatch.setitem(r.ANALYTICS_TOOLS, "get_aml_summary", broken)
    out = r.build_tool_registry(_opener(log))["get_aml_summary"](
        start_date="2022-09-07", end_date="2022-09-07"
    )
    assert log == ["opened", "closed"]
    assert out["status"] == "error"
    assert out["data"] == {"error": "TOOL_UNAVAILABLE"}
    assert out["meta"]["source"] == "assistant"
    assert out["meta"]["latency_ms"] >= 0
    ToolResponse.model_validate(out)
    RefusalData.model_validate(out["data"])
    validate_tool_output("get_aml_summary", out)  # what the orchestrator checks


def test_the_failure_is_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(_s: Session, **_kw: Any) -> dict[str, Any]:
        raise RuntimeError("boom")

    monkeypatch.setitem(r.ANALYTICS_TOOLS, "get_aml_trends", broken)
    r.build_tool_registry(_opener([]))["get_aml_trends"]()
    assert "get_aml_trends" in caplog.text


def test_a_bad_argument_is_tool_unavailable_too() -> None:
    out = r.build_tool_registry(_no_session)["list_aml_rules"](nope=1)
    assert out["data"] == {"error": "TOOL_UNAVAILABLE"}


def test_a_tool_takes_its_arguments_without_a_session() -> None:
    for name, tool in r.build_tool_registry(_no_session).items():
        assert "session" not in inspect.signature(tool).parameters, name
