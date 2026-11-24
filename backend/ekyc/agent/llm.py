"""The thin LLM interface. No vendor SDK is imported here.

Each provider (D-009: Claude Opus for the demo and the final checkpoint, Gemini for the nightly
runs, each member's own choice in development) is an adapter that implements `LLMClient` in its own module. Every
caller handles `LLMUnavailable` by falling back to a fixed, deterministic path, so the
system runs end to end with the LLM switched off (eval-plan S-6, ablation "LLM off").
"""

from collections.abc import Mapping
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from ekyc.observe import observe

T = TypeVar("T", bound=BaseModel)

_SENSITIVE_INPUT_FIELDS = frozenset(
    {
        "address",
        "back_img",
        "front_image",
        "front_img",
        "full_name",
        "id_number",
        "image",
        "images",
        "ocr_text",
        "place_of_origin",
        "place_of_residence",
        "portrait_img",
        "raw_image",
    }
)
_PROMPT_INPUT_FIELDS = {
    "planner_system/v1": frozenset({"completed", "remaining"}),
    "reviewer_explanation/v1": frozenset({"checks"}),
    "investigator_system/v1": frozenset({"template_note", "tool_results"}),
}


def _contains_sensitive_field(value: object) -> bool:
    if isinstance(value, Mapping):
        return any(
            str(key).lower() in _SENSITIVE_INPUT_FIELDS
            or _contains_sensitive_field(item)
            for key, item in value.items()
        )
    if isinstance(value, list | tuple):
        return any(_contains_sensitive_field(item) for item in value)
    return False


def _input_is_allowed(prompt_id: str, data: Mapping[str, Any]) -> bool:
    allowed = _PROMPT_INPUT_FIELDS.get(prompt_id)
    return not _contains_sensitive_field(data) and (
        allowed is None or set(data) <= allowed
    )


class LLMUnavailable(Exception):
    """The LLM is off, failed, timed out or returned something that is not the schema."""


class LLMInvalidOutput(LLMUnavailable):
    """The model answered, but the answer did not match the schema."""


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


class ObservedLLM:
    """Any `LLMClient`, with each call logged as `llm.call`: the prompt id, the schema, the
    client, the outcome (`ok`, `fallback` or `blocked`) and the latency. Known prompt versions
    also reject fields outside their input allow-list. Never the data sent or the answer
    (eval-plan S-10). The service layer wraps every client it hands the agent in one."""

    def __init__(self, inner: LLMClient) -> None:
        self.inner = inner

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        failed: LLMUnavailable | None = None
        with observe(
            "llm.call",
            prompt_id=prompt_id,
            schema=schema.__name__,
            client=type(self.inner).__name__,
        ) as o:
            if not _input_is_allowed(prompt_id, data):
                o.note(outcome="blocked")
                raise LLMUnavailable("LLM input blocked")
            try:
                answer = self.inner.structured(
                    prompt_id=prompt_id, data=data, schema=schema
                )
                o.note(outcome="ok")
            except LLMUnavailable as e:  # expected: the caller falls back
                o.note(outcome="fallback")
                failed = e
        if failed is not None:
            raise failed
        return answer
