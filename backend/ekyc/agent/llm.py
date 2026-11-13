"""The thin LLM interface. No vendor SDK is imported here.

Each provider (D-009: Claude Opus for the demo and the final checkpoint, Gemini for the nightly
runs, each member's own choice in development) is an adapter that implements `LLMClient` in its own module. Every
caller handles `LLMUnavailable` by falling back to a fixed, deterministic path, so the
system runs end to end with the LLM switched off (eval-plan S-6, ablation "LLM off").
"""

from collections.abc import Mapping
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMUnavailable(Exception):
    """The LLM is off, failed, timed out or returned something that is not the schema."""


class LLMClient(Protocol):
    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        """Return an instance of `schema`, or raise LLMUnavailable.

        `prompt_id` names a versioned prompt in ekyc/agent/prompts/. `data` is typed tool data,
        sent separately from the instructions and never concatenated into them (prompt
        injection, eval-plan S-5). It never holds images, full ID numbers, full names or
        addresses (S-10).
        """
        ...


class DisabledLLM:
    """LLM switched off: every call falls back. The default (`LLM_PROVIDER=disabled`)."""

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        raise LLMUnavailable("LLM disabled")
