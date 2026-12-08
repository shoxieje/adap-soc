"""A conversation's title: a short Vietnamese topic line from its first question.

The LLM proposes one from the question, sent as typed data (`assistant_title/v1`); the caller
checks it with the output guardrail. With the LLM off, failed, or its title rejected, the
title is the question cut short. The caller passes only a question with no personal data.
"""

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ekyc.agent.llm import LLMClient, LLMUnavailable

PROMPT_ID = "assistant_title/v1"
MAX_TITLE_CHARS = 80


class TitleDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=MAX_TITLE_CHARS)


def _one_line(text: str) -> str:
    return " ".join(text.split())


def fallback_title(question: str) -> str:
    """The question on one line, cut at a word boundary to at most `MAX_TITLE_CHARS`."""
    line = _one_line(question)
    if len(line) <= MAX_TITLE_CHARS:
        return line
    cut = line[: MAX_TITLE_CHARS - 1]
    head, space, _ = cut.rpartition(" ")
    return f"{head if space and head else cut}…"


def draft_title(llm: LLMClient, question: str) -> str | None:
    """The LLM's title on one line, or None when it is off, fails or answers nothing."""
    try:
        answer = llm.structured(
            prompt_id=PROMPT_ID, data={"question": question}, schema=TitleDraft
        )
    except LLMUnavailable, ValidationError:
        return None
    title = _one_line(answer.title).strip("\"'“”")
    return title or None
