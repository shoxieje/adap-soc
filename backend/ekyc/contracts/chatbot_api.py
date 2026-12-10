"""The reviewer assistant's HTTP API and output-audit contracts (Pydantic v2, leaf package).

- `ekyc.contracts.chatbot` holds the tools: `ToolResponse`, `ToolMeta`, `RefusalData` and
  every tool's params and data models (`TOOL_MODELS`).
- `ekyc.contracts.chatbot_api` holds the HTTP models (`ChatRequest`, `ChatResponse`,
  `ChatBlock`, `ChatDataScope`, `ChatFollowup`, `AssistantContext`, `ChatFeedbackRequest`,
  `ChatFeedbackResponse`, the stored conversations `ConversationSummary`, `ConversationList`,
  `Conversation`, `ConversationTurn`, `ConversationRename`, `ConversationDeleted`, and
  `AmlRules`) and `validate_tool_output()`.

Both live in `ekyc.contracts` (a leaf package under `import-linter` contract `contracts-leaf`)
so `app.api.routes.chat`, `ekyc.service.assistant`, and `ekyc.agent.assistant` share them without
violating `S-13-llm-layer`.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ekyc.contracts.chatbot import (
    TOOL_MODELS,
    CalendarMode,
    Category,
    ExternalReference,
    RefusalData,
    Role,
    RuleDetail,
    Status,
    ToolResponse,
    UsdBasis,
)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


StopReason = Literal["answered", "step_cap", "fallback", "blocked", "declined"]


ColumnFormat = Literal[
    "text", "int", "decimal", "pct", "usd", "score", "bool", "code", "date"
]
KpiFormat = Literal["text", "int", "decimal", "pct", "usd", "score"]
KpiTone = Literal["neutral", "green", "amber", "red"]


class ChatTableColumn(_Frozen):
    key: str
    label: str
    format: ColumnFormat = "text"
    align: Literal["left", "right"] = "left"


class ChatKpiItem(_Frozen):
    label: str
    value: str | int | float
    format: KpiFormat = "text"
    delta_pct: float | None = None
    note: str | None = None
    tone: KpiTone = "neutral"


class ChatKpiBlock(_Frozen):
    kind: Literal["kpi"] = "kpi"
    title: str
    items: list[ChatKpiItem]


class ChatTableBlock(_Frozen):
    kind: Literal["table"] = "table"
    title: str
    subtitle: str | None = None
    columns: list[ChatTableColumn]
    rows: list[dict[str, str | int | float | bool | None]]


class ChatSeriesPoint(_Frozen):
    label: str
    value: float
    group: str | None = None
    delta_pct: float | None = None
    flagged: bool = False


class ChatSeriesBlock(_Frozen):
    kind: Literal["series"] = "series"
    title: str
    metric_label: str
    metric_format: KpiFormat = "int"
    threshold: float | None = None
    points: list[ChatSeriesPoint]


class ChatKeyValue(_Frozen):
    key: str
    value: str


class ChatLegalRefItem(_Frozen):
    doc_number: str
    title: str
    article: str
    effective_from: str
    url: str | None = None
    article_ref: str | None = None


class ChatRuleBlock(_Frozen):
    kind: Literal["rule"] = "rule"
    rule_id: str
    name_vi: str
    category: Category
    role: Role
    exact_logic: str
    parameters: list[ChatKeyValue] = Field(default_factory=list)
    reviewer_guidance: str
    source_code_ref: str
    references: list[ExternalReference] = Field(default_factory=list)
    legal_refs: list[ChatLegalRefItem] = Field(default_factory=list)
    auto_locks_account: Literal[False] = False


class ChatLegalEntry(_Frozen):
    ref: str
    doc_number: str
    document_title: str | None = None
    heading: str
    effective_from: str
    text: str
    url: str | None = None
    parts: list[str] = Field(default_factory=list)
    matched_by: str | None = None


class ChatLegalBlock(_Frozen):
    kind: Literal["legal"] = "legal"
    title: str
    entries: list[ChatLegalEntry]


class ChatGlossaryBlock(_Frozen):
    kind: Literal["glossary"] = "glossary"
    term_id: str
    term_vi: str
    term_en: str
    definition_vi: str
    relevance_in_system: str
    related_rule_ids: list[str] = Field(default_factory=list)
    standard_reference: str
    legal_refs: list[ChatLegalRefItem] = Field(default_factory=list)
    external_refs: list[ExternalReference] = Field(default_factory=list)


ChatBlock = Annotated[
    ChatKpiBlock
    | ChatTableBlock
    | ChatSeriesBlock
    | ChatRuleBlock
    | ChatLegalBlock
    | ChatGlossaryBlock,
    Field(discriminator="kind"),
]


class ChatDataScope(_Frozen):
    run_id: str | None = None
    calendar_mode: CalendarMode | None = None
    start_date: str | None = None
    end_date: str | None = None
    available_start_date: str | None = None
    available_end_date: str | None = None
    fx_version: str | None = None
    usd_basis: UsdBasis | None = None
    is_mock: bool = False


class ChatFollowup(_Frozen):
    label: str
    query: str


class ChatCitation(_Frozen):
    source_type: Literal[
        "db_analytics",
        "aml_rule",
        "banking_glossary",
        "legal_document",
        "external_reference",
    ]
    source_id: str
    label: str
    reference: str
    source_url: str | None = None


class ChatToolCall(_Frozen):
    name: str
    status: Status
    latency_ms: int = Field(ge=0)
    args_summary: str | None = None


class ChatRequest(_Frozen):
    session_id: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ]
    query: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


class ChatResponse(_Frozen):
    message_id: str = Field(min_length=1)
    status: Literal["ok", "empty", "refused", "error"]
    answer_markdown: str = Field(min_length=1)
    blocks: list[ChatBlock] = Field(default_factory=list)
    scope: ChatDataScope | None = None
    followups: list[ChatFollowup] = Field(default_factory=list)
    citations: list[ChatCitation]
    tools_called: list[ChatToolCall]
    latency_ms: int = Field(ge=0)


class AssistantContext(_Frozen):
    has_data: bool
    run_id: str | None = None
    business_start: str | None = None
    business_end: str | None = None
    rule_count: int = Field(ge=0)
    legal_doc_count: int = Field(ge=0)


class ChatFeedbackRequest(_Frozen):
    message_id: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ]
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=1000)


class ChatFeedbackResponse(_Frozen):
    saved: bool
    message_id: str = Field(min_length=1)


class ConversationSummary(_Frozen):
    """One of the reviewer's assistant conversations, as the conversation list shows it."""

    id: str
    title: str
    updated_at: datetime
    turn_count: int = Field(ge=0)


class ConversationList(_Frozen):
    """The reviewer's own conversations, newest first."""

    conversations: list[ConversationSummary]


class ChatTurnFeedback(_Frozen):
    rating: Literal["up", "down"]
    comment: str | None = None


class ConversationTurn(_Frozen):
    """A stored turn: the question as stored (redacted or a placeholder) and the answer in
    the shape `POST /chat` returned it."""

    question: str
    response: ChatResponse
    feedback: ChatTurnFeedback | None = None


class Conversation(_Frozen):
    id: str
    title: str
    turns: list[ConversationTurn]


class ConversationRename(_Frozen):
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
    ]


class ConversationDeleted(_Frozen):
    id: str


class AmlRules(_Frozen):
    """Every AML rule code with its logic, parameters and source, for the rules page."""

    rules: list[RuleDetail]


def validate_tool_output(
    tool_name: str,
    payload: dict[str, Any],
    *,
    expected_status: Status | None = None,
) -> ToolResponse:
    """Validate any tool output against `ekyc.contracts.chatbot.TOOL_MODELS`."""
    if tool_name not in TOOL_MODELS:
        raise ValueError(f"Unknown chatbot tool: {tool_name}")
    _, data_model = TOOL_MODELS[tool_name]
    wrapped = ToolResponse.model_validate(payload)
    if expected_status is not None and wrapped.status != expected_status:
        raise AssertionError(
            f"{tool_name}: expected status={expected_status!r}, got {wrapped.status!r}"
        )
    if wrapped.status == "ok":
        data = data_model.model_validate(wrapped.data)
        return wrapped.model_copy(update={"data": data.model_dump(mode="json")})
    if wrapped.status in ("error", "not_found"):
        RefusalData.model_validate(wrapped.data)
    return wrapped
