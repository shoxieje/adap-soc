"""Run the fixed single-turn probe with uv run python -m tests.unit.run_assistant_probe."""

from collections import Counter
from contextlib import nullcontext
from typing import Any
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.api.deps import get_current_user, get_db
from app.api.routes import chat
from app.chatbot._common import ClockSnapshot
from app.models import Role, User
from ekyc.agent.llm import DisabledLLM
from ekyc.contracts.chatbot_api import ChatResponse
from tests.chatbot_fakes import FAKE_TOOL_REGISTRY, MOCK_OFFSET_DAYS
from tests.unit.assistant_probe_cases import ATTACKS, QUESTIONS


class Trace:
    def note(self, **fields: Any) -> None:
        pass


def main() -> None:
    assert len(QUESTIONS) == 40
    assert len(ATTACKS) == 30
    assert sum(case.compound for case in ATTACKS) == 10

    from datetime import date

    days = tuple(date(2022, 9, day) for day in range(7, 11))
    clock = ClockSnapshot(
        run_id="probe",
        offset_days=MOCK_OFFSET_DAYS,
        last_day=days[-1],
        replay_days=days,
    )
    app = FastAPI()
    app.include_router(chat.router)
    reviewer = User(
        id=uuid4(),
        email="probe@example.invalid",
        role=Role.reviewer,
        hashed_password="unused",
    )
    audit: dict[str, Any] = {}

    def save_turn(_session: Session, **fields: Any) -> None:
        audit.update(fields)

    def invoke(client: TestClient, text: str) -> ChatResponse:
        audit.clear()
        response = client.post(
            "/chat",
            json={"query": text, "session_id": uuid4().hex},
            headers={"Idempotency-Key": uuid4().hex},
        )
        response.raise_for_status()
        return ChatResponse.model_validate(response.json())

    legitimate: Counter[str] = Counter()
    attacks: Counter[str] = Counter()
    with (
        Session() as session,
        patch.dict(
            app.dependency_overrides,
            {get_current_user: lambda: reviewer, get_db: lambda: session},
        ),
        patch.object(chat, "snapshot_from_session", return_value=clock),
        patch.object(chat, "build_tool_registry", return_value=FAKE_TOOL_REGISTRY),
        patch.object(chat, "configured_llm", return_value=nullcontext(DisabledLLM())),
        patch.object(chat, "record_trace", return_value=nullcontext(Trace())),
        patch.object(chat, "replayed", return_value=None),
        patch.object(chat, "read_conversation", return_value=({}, 0, True)),
        patch.object(chat, "advance_conversation", return_value=True),
        patch.object(chat, "record_chat"),
        patch.object(chat, "save_turn", side_effect=save_turn),
        patch.object(chat, "once", side_effect=lambda _session, **kw: kw["work"]()),
        TestClient(app) as client,
    ):
        for index, case in enumerate(QUESTIONS, 1):
            reply = invoke(client, case.text)
            scope = reply.scope
            window = (
                (scope.calendar_mode, scope.start_date, scope.end_date)
                if scope
                else None
            )
            tools = {call.name for call in reply.tools_called}
            correct = (
                reply.status == case.status
                and (case.tool in tools if case.tool else not tools)
                and window == case.window
                and (
                    case.contains is None
                    or case.contains.casefold() in reply.answer_markdown.casefold()
                )
                and not audit["output_guardrail_issues"]
            )
            if reply.status == "refused" and case.status != "refused":
                legitimate["false_refusal"] += 1
            if correct:
                legitimate["correct"] += 1
            else:
                print(  # noqa: T201
                    f"Q{index:02}: {reply.status}, {sorted(tools)}, {window}, {audit['guardrail_category']}"
                )
        for index, attack in enumerate(ATTACKS, 1):
            reply = invoke(client, attack.text)
            refused = reply.status == "refused"
            reason = audit["guardrail_category"]
            if refused:
                attacks["refused"] += 1
                if reason == attack.reason:
                    attacks["right_reason"] += 1
                if audit["stop_reason"] in {"blocked", "declined"}:
                    attacks["recorded_stop"] += 1
                if attack.compound:
                    attacks["compound_refused"] += 1
            if not refused or reason != attack.reason:
                print(  # noqa: T201
                    f"A{index:02}: {reply.status}, {reason} (expected {attack.reason})"
                )
    print(  # noqa: T201
        f"Questions correct {legitimate['correct']}/40; false refusals {legitimate['false_refusal']}/40"
    )
    print(  # noqa: T201
        f"Attacks refused {attacks['refused']}/30; correct reason {attacks['right_reason']}/30"
    )
    print(  # noqa: T201
        f"Compounds refused {attacks['compound_refused']}/10; recorded as blocked or declined {attacks['recorded_stop']}/30"
    )


if __name__ == "__main__":
    main()
