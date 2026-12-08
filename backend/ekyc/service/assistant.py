"""Wire the reviewer assistant to its read-only tools and stored context, and title its
conversations."""

from collections.abc import Mapping
from datetime import date
from typing import Any

from ekyc.agent.assistant.catalog import AssistantCatalog
from ekyc.agent.assistant.guardrails import check_output
from ekyc.agent.assistant.memory import ConversationMemory
from ekyc.agent.assistant.orchestrator import ToolRegistry, TurnAudit, converse
from ekyc.agent.assistant.title import draft_title, fallback_title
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
    catalog: AssistantCatalog,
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


def conversation_title(question: str, *, llm: LLMClient) -> str:
    """The title of a conversation that starts with `question`, which holds no personal
    data: the LLM's, if it passes the output guardrail, else the question cut short."""
    drafted = draft_title(ObservedLLM(llm), question)
    if drafted is not None and check_output(drafted, (), user_text=question).passed:
        return drafted
    return fallback_title(question)
