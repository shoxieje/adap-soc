"""The assistant's tools as the chat route injects them.

`build_tool_registry(open_session)` gives every tool of the contract (`TOOL_MODELS`) under its
contract name. The five analytics tools read the database, each call in its own short session from
`open_session` that is closed when the call returns: a turn's LLM calls run between tool calls
with no connection or transaction held (architecture system rule 3). The knowledge and legal tools read
checked-in files and need none. The orchestrator calls a tool with its params model's fields
only (`ekyc/agent/assistant/orchestrator.py`, `_dispatch`).

Any exception of any tool is logged and becomes the answer `_dispatch` gives for a tool it
cannot use: `status = error`, `data.error = TOOL_UNAVAILABLE`, `meta.source = assistant`, with
the call's latency.
"""

import logging
import time
from collections.abc import Callable
from typing import Any, Final

from sqlmodel import Session

from app.chatbot._common import elapsed_ms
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
    get_legal_outline,
    list_legal_documents,
    search_legal_articles,
)
from ekyc.contracts.chatbot import ToolMeta, ToolResponse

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
    "get_legal_outline": get_legal_outline,
    "search_legal_articles": search_legal_articles,
    "list_legal_documents": list_legal_documents,
}
KNOWLEDGE_TOOLS: Final[dict[str, Tool]] = {
    "list_aml_rules": list_aml_rules,
    "get_aml_rule_detail": get_aml_rule_detail,
    "lookup_banking_term": lookup_banking_term,
}


def _guarded(name: str, call: Tool) -> Tool:
    def guarded(**arguments: Any) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            return call(**arguments)
        except Exception:
            log.exception("chatbot tool %s failed; answered %s", name, TOOL_UNAVAILABLE)
            return (
                ToolResponse(
                    status="error",
                    data={"error": TOOL_UNAVAILABLE},
                    meta=ToolMeta(source="assistant"),
                )
                .with_latency(elapsed_ms(started))
                .as_dict()
            )

    return guarded


def _reading(open_session: Callable[[], Session], tool: Tool) -> Tool:
    def reading(**arguments: Any) -> dict[str, Any]:
        with open_session() as session:
            return tool(session, **arguments)

    return reading


def build_tool_registry(open_session: Callable[[], Session]) -> dict[str, Tool]:
    """Every contract tool by name; an analytics tool reads in its own session from `open_session`."""
    return {
        **{
            name: _guarded(name, _reading(open_session, tool))
            for name, tool in ANALYTICS_TOOLS.items()
        },
        **{
            name: _guarded(name, tool)
            for name, tool in {**KNOWLEDGE_TOOLS, **LEGAL_TOOLS}.items()
        },
    }
