"""The copilot's tools as the chat route injects them, and the replay days it may ask for.

`build_tool_registry(session)` gives every tool of the contract (`TOOL_MODELS`) under its
contract name, bound to the request's session: the five 2A tools and the three 2C (legal)
tools read with it, the three 2B tools need none. The orchestrator calls a tool with its params model's fields only
(`ekyc/agent/copilot/orchestrator.py`, `_dispatch`).

Each 2A or 2C call runs in a savepoint (`session.begin_nested()`). A tool only reads, but a database
error inside it would leave the request's transaction aborted, and the route's `once()` could
not commit; the savepoint's rollback keeps it usable. A 2B tool reads no table, so it takes no
savepoint. Any exception of any tool is logged and becomes the answer `_dispatch` gives for a
tool it cannot use: `status = error`, `data.error = TOOL_UNAVAILABLE`, `meta.source = copilot`,
with the call's latency.

`available_days(session)` is the last day the current run has played, in both calendars
(business = file day + `offset_days`); None before the first day or with no run.
"""

import logging
import time
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import date
from typing import Any, Final

from sqlmodel import Session

from app.chatbot._common import elapsed_ms, snapshot_from_session, to_business_day
from app.chatbot.tools_analytics import (
    get_aml_drift_and_network_overview,
    get_aml_summary,
    get_aml_trends,
    get_channel_and_currency_breakdown,
    get_top_flagged_rules,
)
from app.chatbot.tools_knowledge import (
    get_aml_rule_detail,
    list_aml_rules,
    lookup_banking_term,
)
from app.chatbot.tools_legal import (
    get_legal_article,
    list_legal_documents,
    search_legal_articles,
)
from app.chatbot.tools_web import search_banking_web
from ekyc.contracts.chatbot import CalendarMode, ToolMeta, ToolResponse

log = logging.getLogger(__name__)

Tool = Callable[..., dict[str, Any]]

TOOL_UNAVAILABLE: Final = "TOOL_UNAVAILABLE"
ANALYTICS_TOOLS: Final[dict[str, Tool]] = {
    "get_aml_summary": get_aml_summary,
    "get_aml_trends": get_aml_trends,
    "get_top_flagged_rules": get_top_flagged_rules,
    "get_channel_and_currency_breakdown": get_channel_and_currency_breakdown,
    "get_aml_drift_and_network_overview": get_aml_drift_and_network_overview,
}
LEGAL_TOOLS: Final[dict[str, Tool]] = {
    "get_legal_article": get_legal_article,
    "search_legal_articles": search_legal_articles,
    "list_legal_documents": list_legal_documents,
}
KNOWLEDGE_TOOLS: Final[dict[str, Tool]] = {
    "list_aml_rules": list_aml_rules,
    "get_aml_rule_detail": get_aml_rule_detail,
    "lookup_banking_term": lookup_banking_term,
}
WEB_TOOLS: Final[dict[str, Tool]] = {
    "search_banking_web": search_banking_web,
}


def _guarded(
    name: str, call: Tool, savepoint: Callable[[], AbstractContextManager[Any]]
) -> Tool:
    def guarded(**arguments: Any) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            with savepoint():
                return call(**arguments)
        except Exception:
            log.exception("chatbot tool %s failed; answered %s", name, TOOL_UNAVAILABLE)
            return (
                ToolResponse(
                    status="error",
                    data={"error": TOOL_UNAVAILABLE},
                    meta=ToolMeta(source="copilot"),
                )
                .with_latency(elapsed_ms(started))
                .as_dict()
            )

    return guarded


def _bound(session: Session, tool: Tool) -> Tool:
    def bound(**arguments: Any) -> dict[str, Any]:
        return tool(session, **arguments)

    return bound


def build_tool_registry(session: Session) -> dict[str, Tool]:
    """Every contract tool by name; a 2A or 2C tool reads with `session`, in a savepoint."""
    return {
        **{
            name: _guarded(name, _bound(session, tool), lambda: session.begin_nested())
            for name, tool in {**ANALYTICS_TOOLS, **LEGAL_TOOLS}.items()
        },
        **{
            name: _guarded(name, tool, nullcontext)
            for name, tool in {**KNOWLEDGE_TOOLS, **WEB_TOOLS}.items()
        },
    }


def available_days(session: Session) -> dict[CalendarMode, date | None]:
    """The current run's last played day in each calendar; None when there is none."""
    clock = snapshot_from_session(session)
    if clock is None or clock.last_day is None:
        return {"business": None, "file": None}
    return {
        "business": to_business_day(clock.last_day, clock.offset_days),
        "file": clock.last_day,
    }
