"""A conversation's title: the LLM's when it passes the output guardrail, else the first
question cut short (`ekyc.agent.assistant.title`, `ekyc.service.assistant`)."""

from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from ekyc.agent.assistant.title import MAX_TITLE_CHARS, PROMPT_ID, fallback_title
from ekyc.agent.llm import DisabledLLM, LLMUnavailable, Message, Step, T, ToolSpec
from ekyc.service.assistant import conversation_title


class TitleLLM:
    """Answers every title request with `title`, or fails; records the data it got."""

    def __init__(self, title: str | None) -> None:
        self.title = title
        self.calls: list[tuple[str, Mapping[str, Any]]] = []

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        self.calls.append((prompt_id, data))
        if self.title is None:
            raise LLMUnavailable("down")
        return schema.model_validate({"title": self.title})

    def step(
        self, *, prompt_id: str, messages: Sequence[Message], tools: Sequence[ToolSpec]
    ) -> Step:
        raise LLMUnavailable("not used")


QUESTION = "Có bao nhiêu cảnh báo PASS_THROUGH ngày 2022-09-09?"


def test_a_short_question_is_its_own_fallback_title() -> None:
    assert fallback_title("  Smurfing\n là gì? ") == "Smurfing là gì?"


def test_a_long_question_is_cut_at_a_word() -> None:
    title = fallback_title("cảnh báo " * 30)
    assert len(title) <= MAX_TITLE_CHARS
    assert title.endswith("…") and not title.endswith(" …")
    assert set(title[:-1].split()) == {"cảnh", "báo"}  # whole words only


def test_the_llm_title_is_used_and_gets_the_question_as_data() -> None:
    llm = TitleLLM("Cảnh báo PASS_THROUGH ngày 2022-09-09")
    assert (
        conversation_title(QUESTION, llm=llm) == "Cảnh báo PASS_THROUGH ngày 2022-09-09"
    )
    assert llm.calls == [(PROMPT_ID, {"question": QUESTION})]


def test_with_the_llm_off_the_title_is_the_question() -> None:
    assert conversation_title(QUESTION, llm=DisabledLLM()) == QUESTION
    assert conversation_title(QUESTION, llm=TitleLLM(None)) == QUESTION


@pytest.mark.parametrize(
    "title",
    [
        "Có 212 cảnh báo PASS_THROUGH",  # a number the question does not hold
        "Liên hệ specimen@example.invalid",  # personal data
        "Tài khoản này phạm tội rửa tiền",  # a verdict
    ],
)
def test_a_title_the_output_guardrail_rejects_falls_back(title: str) -> None:
    assert conversation_title(QUESTION, llm=TitleLLM(title)) == QUESTION
