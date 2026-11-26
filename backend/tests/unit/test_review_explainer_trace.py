"""The reviewer explainer's trace is a follow-up of the onboarding run, not a run with an
outcome of its own (the overview counts runs and outcomes from `onboarding.run`)."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from app import onboarding
from ekyc.agent.llm import DisabledLLM


def test_explainer_trace_records_no_outcome(monkeypatch: pytest.MonkeyPatch) -> None:
    traces: list[tuple[str, dict[str, Any]]] = []

    class Obs:
        def __init__(self) -> None:
            self.fields: dict[str, Any] = {}

        def note(self, **kw: Any) -> None:
            self.fields.update(kw)

    @contextmanager
    def fake_record_trace(name: str, **_: Any) -> Iterator[Obs]:
        o = Obs()
        yield o
        traces.append((name, o.fields))

    @contextmanager
    def disabled() -> Iterator[DisabledLLM]:
        yield DisabledLLM()

    monkeypatch.setattr(onboarding, "record_trace", fake_record_trace)
    monkeypatch.setattr(onboarding, "configured_llm", disabled)

    text = onboarding.render_review_explanation(
        onboarding.ReviewExplanationInput(case_id="c1", outcome="AMBER", results=())
    )

    assert text
    assert traces == [("agent.explainer", {})]
