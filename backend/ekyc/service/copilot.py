"""Wire the reviewer copilot to its read-only tools and stored context."""

from collections.abc import Mapping
from datetime import date
from typing import Any

from ekyc.agent.copilot.catalog import CopilotCatalog
from ekyc.agent.copilot.memory import ConversationMemory
from ekyc.agent.copilot.orchestrator import ToolRegistry, TurnAudit, converse
from ekyc.agent.llm import LLMClient, ObservedLLM
from ekyc.contracts.chatbot import CalendarMode
from ekyc.contracts.chatbot_api import ChatRequest, ChatResponse


def run_chat(
    request: ChatRequest,
    *,
    llm: LLMClient,
    tools: ToolRegistry,
    last_days: Mapping[CalendarMode, date],
    context: dict[str, Any],
    catalog: CopilotCatalog,
    first_file_day: date | None = None,
) -> tuple[ChatResponse, dict[str, Any], TurnAudit]:
    reply, memory, audit = converse(
        request,
        llm=ObservedLLM(llm),
        tools=tools,
        last_days=last_days,
        memory=ConversationMemory.from_context(context),
        catalog=catalog,
        first_file_day=first_file_day,
    )
    return reply, memory.model_dump(mode="json"), audit
