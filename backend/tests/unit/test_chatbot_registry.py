"""`app.chatbot.registry`: every tool of the contract bound to one session, each call in a
savepoint, any failure the orchestrator's `TOOL_UNAVAILABLE` answer. No database."""

import inspect
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any, cast

import pytest
from sqlalchemy.exc import OperationalError
from sqlmodel import Session

from app.chatbot import _common, tools_analytics, tools_knowledge, tools_legal
from app.chatbot import registry as r
from app.models import BusinessClock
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
    """Counts the savepoints and how each ended."""

    def __init__(self) -> None:
        self.savepoints: list[str] = []

    @contextmanager
    def begin_nested(self) -> Iterator[None]:
        try:
            yield
        except BaseException:
            self.savepoints.append("rolled back")
            raise
        self.savepoints.append("released")


def _session() -> tuple[FakeSession, Session]:
    fake = FakeSession()
    return fake, cast(Session, fake)


def test_the_registry_has_every_tool_of_the_contract() -> None:
    _, session = _session()
    assert set(r.build_tool_registry(session)) == set(TOOL_MODELS)
    assert len(r.build_tool_registry(session)) == 12


@pytest.mark.parametrize("name", ANALYTICS)
def test_an_analytics_tool_gets_the_session_and_the_arguments(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, session = _session()
    seen: list[Any] = []

    def tool(s: Session, **kwargs: Any) -> dict[str, Any]:
        seen.append((s, kwargs))
        return {"status": "ok"}

    monkeypatch.setitem(r.ANALYTICS_TOOLS, name, tool)
    out = r.build_tool_registry(session)[name](start_date="2022-09-07")
    assert out == {"status": "ok"}
    assert seen == [(session, {"start_date": "2022-09-07"})]
    assert fake.savepoints == ["released"]


def test_a_knowledge_tool_answers_as_called_directly() -> None:
    fake, session = _session()
    tools = r.build_tool_registry(session)
    via = tools["get_aml_rule_detail"](rule_id="PASS_THROUGH")
    direct = tools_knowledge.get_aml_rule_detail(rule_id="PASS_THROUGH")
    via["meta"]["latency_ms"] = direct["meta"]["latency_ms"] = 0
    assert via == direct
    assert fake.savepoints == []  # a 2B tool reads no table


def test_a_knowledge_tool_needs_no_session() -> None:
    tools = r.build_tool_registry(cast(Session, None))
    assert tools["list_aml_rules"]()["status"] == "ok"


def test_the_analytics_tools_are_the_real_ones() -> None:
    for name in ANALYTICS:
        assert r.ANALYTICS_TOOLS[name] is getattr(tools_analytics, name)
    for name in LEGAL:
        assert r.LEGAL_TOOLS[name] is getattr(tools_legal, name)


@pytest.mark.parametrize("name", LEGAL)
def test_a_legal_tool_gets_the_session_in_a_savepoint(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, session = _session()
    seen: list[Any] = []

    def tool(s: Session, **kwargs: Any) -> dict[str, Any]:
        seen.append((s, kwargs))
        return {"status": "ok"}

    monkeypatch.setitem(r.LEGAL_TOOLS, name, tool)
    assert r.build_tool_registry(session)[name](ref="x") == {"status": "ok"}
    assert seen == [(session, {"ref": "x"})]
    assert fake.savepoints == ["released"]


@pytest.mark.parametrize(
    "error",
    [
        OperationalError("SELECT 1", {}, Exception("server closed the connection")),
        RuntimeError("boom"),
        ZeroDivisionError(),
    ],
)
def test_any_failure_is_tool_unavailable_and_the_savepoint_rolls_back(
    error: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, session = _session()

    def broken(_s: Session, **_kw: Any) -> dict[str, Any]:
        raise error

    monkeypatch.setitem(r.ANALYTICS_TOOLS, "get_aml_summary", broken)
    out = r.build_tool_registry(session)["get_aml_summary"](
        start_date="2022-09-07", end_date="2022-09-07"
    )
    assert fake.savepoints == ["rolled back"]
    assert out["status"] == "error"
    assert out["data"] == {"error": "TOOL_UNAVAILABLE"}
    assert out["meta"]["source"] == "copilot"
    assert out["meta"]["latency_ms"] >= 0
    ToolResponse.model_validate(out)
    RefusalData.model_validate(out["data"])
    validate_tool_output("get_aml_summary", out)  # what the orchestrator checks


def test_the_failure_is_logged(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    _, session = _session()

    def broken(_s: Session, **_kw: Any) -> dict[str, Any]:
        raise RuntimeError("boom")

    monkeypatch.setitem(r.ANALYTICS_TOOLS, "get_aml_trends", broken)
    r.build_tool_registry(session)["get_aml_trends"]()
    assert "get_aml_trends" in caplog.text


def test_a_bad_argument_is_tool_unavailable_too() -> None:
    _, session = _session()
    out = r.build_tool_registry(session)["list_aml_rules"](nope=1)
    assert out["data"] == {"error": "TOOL_UNAVAILABLE"}


def test_a_bound_tool_takes_the_arguments_without_the_session() -> None:
    _, session = _session()
    for name, tool in r.build_tool_registry(session).items():
        params = inspect.signature(tool).parameters
        assert "session" not in params, name


# ---- available_days -----------------------------------------------------------------------


def test_the_available_days_are_the_clocks(monkeypatch: pytest.MonkeyPatch) -> None:
    run = BusinessClock(
        run_id="r", offset_days=1544, last_day=date(2022, 9, 8), is_current=True
    )
    monkeypatch.setattr(_common, "current_run", lambda _s: run)
    assert r.available_days(cast(Session, None)) == {
        "business": date(2022, 9, 8) + timedelta(days=1544),
        "file": date(2022, 9, 8),
    }


@pytest.mark.parametrize(
    "run",
    [None, BusinessClock(run_id="r", offset_days=3, last_day=None, is_current=True)],
)
def test_no_run_or_no_played_day_has_no_available_day(
    run: BusinessClock | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_common, "current_run", lambda _s: run)
    assert r.available_days(cast(Session, None)) == {"business": None, "file": None}
