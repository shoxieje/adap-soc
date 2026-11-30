"""Wire the reviewer copilot to its read-only tools and stored context."""

from collections.abc import Mapping
from datetime import date
from typing import Any

from ekyc.agent.copilot.orchestrator import ToolRegistry, converse
from ekyc.agent.copilot.router import ConversationMemory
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
) -> tuple[ChatResponse, dict[str, Any]]:
    reply, memory = converse(
        request,
        llm=ObservedLLM(llm),
        tools=tools,
        last_days=last_days,
        memory=ConversationMemory.model_validate(context),
    )
    return reply, memory.model_dump(mode="json")
