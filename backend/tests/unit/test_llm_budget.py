from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, TypeVar

import pytest
from pydantic import BaseModel

from app.llm import BudgetedLLM
from ekyc.agent.llm import (
    LLMUnavailable,
    Message,
    Step,
    ToolSpec,
    Usage,
    collect_usage,
    report_usage,
)

T = TypeVar("T", bound=BaseModel)

DAY = date(2026, 12, 7)


class Answer(BaseModel):
    text: str


class Provider:
    """Answers and reports 1M input tokens of gemini-3.1-flash-lite: $0.25 a call."""

    calls = 0

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        self.calls += 1
        report_usage(Usage("gemini-3.1-flash-lite", 1_000_000, 0))
        return schema.model_validate({"text": "ok"})

    def step(
        self, *, prompt_id: str, messages: Sequence[Message], tools: Sequence[ToolSpec]
    ) -> Step:
        raise LLMUnavailable("not used")


def budgeted(
    provider: Provider, ledger: dict[date, float], budget: float
) -> BudgetedLLM:
    def add(day: date, usd: float) -> None:
        ledger[day] = ledger.get(day, 0.0) + usd

    return BudgetedLLM(
        provider,
        budget_usd=budget,
        spent=lambda day: ledger.get(day, 0.0),
        add=add,
        today=lambda: DAY,
    )


def ask(llm: BudgetedLLM) -> Answer:
    return llm.structured(prompt_id="p/v1", data={}, schema=Answer)


def test_spend_is_recorded_and_passed_on_to_the_observer() -> None:
    ledger: dict[date, float] = {}
    with collect_usage() as seen:
        assert ask(budgeted(Provider(), ledger, 1.0)).text == "ok"
    assert ledger == {DAY: 0.25}
    assert [u.input_tokens for u in seen] == [1_000_000]


def test_no_provider_call_once_the_day_budget_is_reached() -> None:
    provider, ledger = Provider(), dict[date, float]()
    llm = budgeted(provider, ledger, 0.5)
    ask(llm)
    ask(llm)
    with pytest.raises(LLMUnavailable):
        ask(llm)
    assert provider.calls == 2
    assert ledger[DAY] == 0.5
