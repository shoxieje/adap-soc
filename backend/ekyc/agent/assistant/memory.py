"""Bounded multi-turn conversation memory for the reviewer assistant."""

from collections.abc import Mapping
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, ValidationError

from ekyc.agent.guardrails.pii import contains_pii
from ekyc.agent.llm import Message

MAX_TURNS: Final = 6
MAX_USER_CHARS: Final = 500
MAX_ASSISTANT_CHARS: Final = 1200


def _clip(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


class MemoryTurn(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    user: str
    assistant: str


class ConversationMemory(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    turns: tuple[MemoryTurn, ...] = ()

    @classmethod
    def from_context(cls, data: Mapping[str, Any] | None) -> ConversationMemory:
        """Load stored context; start fresh when absent or shaped differently."""
        if not data or "turns" not in data:
            return cls()
        try:
            loaded = cls.model_validate({"turns": data["turns"]})
        except ValidationError:
            return cls()
        return cls(turns=loaded.turns[-MAX_TURNS:])

    def append(self, *, user_text: str, assistant_text: str) -> ConversationMemory:
        """Record one non-blocked turn, clipped to size bounds; skip if PII is present."""
        if contains_pii(user_text) or contains_pii(assistant_text):
            return self
        turn = MemoryTurn(
            user=_clip(user_text, MAX_USER_CHARS),
            assistant=_clip(assistant_text, MAX_ASSISTANT_CHARS),
        )
        return ConversationMemory(turns=(*self.turns, turn)[-MAX_TURNS:])

    def to_messages(self) -> list[Message]:
        """Render stored turns as alternating user/assistant messages for the model."""
        messages: list[Message] = []
        for turn in self.turns:
            messages.append(Message(role="user", text=turn.user))
            messages.append(Message(role="assistant", text=turn.assistant))
        return messages
