"""Set up the configured LLM for the lifetime of an onboarding or batch run."""

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, date, datetime
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel
from sqlalchemy import text

from app.core.config import settings
from app.core.db import engine
from ekyc.agent.gemini import GeminiLLM
from ekyc.agent.llm import (
    DisabledLLM,
    LLMClient,
    LLMUnavailable,
    Message,
    Step,
    ToolSpec,
    Usage,
    collect_usage,
    report_usage,
)
from ekyc.agent.prices import PRICES_PER_MTOK, cost_usd

T = TypeVar("T", bound=BaseModel)
_R = TypeVar("_R")


def _today() -> date:
    return datetime.now(UTC).date()


def spent_usd(day: date) -> float:
    with engine.connect() as conn:
        usd = conn.execute(
            text("SELECT usd FROM llm_spend WHERE day = :d"), {"d": day}
        ).scalar()
    return float(usd or 0.0)


def add_spend(day: date, usd: float) -> None:
    """Committed on its own connection: the spend counts even if the caller rolls back."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO llm_spend (day, usd, calls) VALUES (:d, :u, 1) "
                "ON CONFLICT (day) DO UPDATE SET usd = llm_spend.usd + :u, "
                "calls = llm_spend.calls + 1"
            ),
            {"d": day, "u": usd},
        )


class BudgetedLLM:
    """A provider client that refuses to call once today's spend reaches `budget_usd`. The
    refusal is `LLMUnavailable`, so the caller takes its deterministic fallback. Concurrent
    processes can overshoot by at most the calls already in flight."""

    def __init__(
        self,
        inner: LLMClient,
        *,
        budget_usd: float,
        spent: Callable[[date], float] = spent_usd,
        add: Callable[[date, float], None] = add_spend,
        today: Callable[[], date] = _today,
    ) -> None:
        self.inner = inner
        self._budget = budget_usd
        self._spent = spent
        self._add = add
        self._today = today

    def _call(self, invoke: Callable[[], _R]) -> _R:
        day = self._today()
        if self._spent(day) >= self._budget:
            raise LLMUnavailable("LLM daily budget reached")
        used: list[Usage] = []
        try:
            with collect_usage() as used:
                return invoke()
        finally:
            for u in used:
                self._add(
                    day, cost_usd(u.model, u.input_tokens, u.output_tokens) or 0.0
                )
                report_usage(u)  # on to the caller's ObservedLLM

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        return self._call(
            lambda: self.inner.structured(prompt_id=prompt_id, data=data, schema=schema)
        )

    def step(
        self, *, prompt_id: str, messages: Sequence[Message], tools: Sequence[ToolSpec]
    ) -> Step:
        return self._call(
            lambda: self.inner.step(prompt_id=prompt_id, messages=messages, tools=tools)
        )


@contextmanager
def configured_llm() -> Iterator[LLMClient]:
    """The configured provider under the daily budget. A model without a known price is
    never called: its spend could not be capped."""
    key = settings.GEMINI_API_KEY
    if (
        settings.LLM_PROVIDER == "disabled"
        or key is None
        or settings.LLM_MODEL not in PRICES_PER_MTOK
    ):
        yield DisabledLLM()
        return

    with httpx.Client() as http:
        yield BudgetedLLM(
            GeminiLLM(
                model=settings.LLM_MODEL, api_key=key.get_secret_value(), http=http
            ),
            budget_usd=settings.LLM_DAILY_BUDGET_USD,
        )
