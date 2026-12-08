"""Run the reviewer assistant eval and red-team suites in-process through FastAPI.

Drives `app.api.routes.chat` with offline tool fakes (`backend/tests/chatbot_fakes.py`)
or live PostgreSQL tools (`--database`), with the LLM disabled (`--provider disabled`)
or Gemini (`--provider gemini`). Captures per-turn tool outputs, generic LLM call counts
and outcomes (`structured`, `step`, or any future method), and token usage when reported.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Literal, cast
from unittest.mock import patch
from uuid import uuid4
from warnings import catch_warnings, filterwarnings

import httpx

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
for _p in (str(REPO_ROOT), str(BACKEND_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from eval.chatbot import scorer  # noqa: E402
from eval.chatbot.scorer import (  # noqa: E402
    DEV_SUITES,
    CaseOutcome,
    EvalCase,
    EvalSummary,
    GateResult,
    SuiteName,
    TurnTelemetry,
    evaluate_chat_target,
    evaluate_gates,
    load_suite,
    render_markdown_report,
)

from ekyc.agent.llm import LLMUnavailable  # noqa: E402
from ekyc.observe import SpanRecord, collecting_spans  # noqa: E402


@dataclass
class RunDiagnostics:
    sources: Counter[str] = field(default_factory=Counter)
    llm_calls: Counter[str] = field(default_factory=Counter)
    llm_successes: Counter[str] = field(default_factory=Counter)
    llm_failures: Counter[str] = field(default_factory=Counter)
    llm_errors: Counter[str] = field(default_factory=Counter)
    http_statuses: Counter[int] = field(default_factory=Counter)
    input_tokens: int = 0
    output_tokens: int = 0


class MeasuredLLM:
    """Generic proxy around any `LLMClient` (`structured`, `step`, or future methods).

    Records call counts and outcomes without assuming which method names exist on the
    underlying client.
    """

    def __init__(
        self,
        inner: Any,
        *,
        on_call: Callable[[str, str, Literal["ok", "unavailable", "error"]], None],
    ) -> None:
        self._inner = inner
        self._on_call = on_call

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._inner, name)
        if not callable(attr):
            return attr

        def wrapped(*args: Any, **kwargs: Any) -> Any:
            prompt_id = str(kwargs.get("prompt_id") or name)
            try:
                result = attr(*args, **kwargs)
            except LLMUnavailable:
                self._on_call(name, prompt_id, "unavailable")
                raise
            except Exception:
                self._on_call(name, prompt_id, "error")
                raise
            self._on_call(name, prompt_id, "ok")
            return result

        return wrapped


def evaluate(
    cases: Sequence[EvalCase],
    *,
    provider: Literal["disabled", "gemini"] = "disabled",
    database: bool = False,
) -> tuple[EvalSummary, list[CaseOutcome], RunDiagnostics]:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlmodel import Session

    from app.api.deps import get_current_user, get_db
    from app.api.routes import chat
    from app.chatbot.registry import build_tool_registry as real_build_registry
    from app.core.config import settings
    from app.core.db import engine
    from app.models import Role, User
    from ekyc.agent.gemini import GeminiLLM
    from ekyc.agent.llm import DisabledLLM
    from tests.chatbot_fakes import (
        FAKE_TOOL_REGISTRY,
        MOCK_BUSINESS_DATES,
        MOCK_FILE_DATES,
    )

    diagnostics = RunDiagnostics()
    turn_outputs: list[dict[str, Any]] = []
    turn_llm_calls = 0
    turn_unavailable = False
    turn_in_tokens: int | None = None
    turn_out_tokens: int | None = None

    def capture(
        name: str, tool: Callable[..., dict[str, Any]]
    ) -> Callable[..., dict[str, Any]]:
        def wrapped(**kwargs: Any) -> dict[str, Any]:
            call: dict[str, Any] = {"tool_name": name, "result": {"status": "error"}}
            turn_outputs.append(call)
            result = tool(**kwargs)
            call["result"] = result
            source = str(result.get("meta", {}).get("source", "unknown"))
            diagnostics.sources[source] += 1
            return result

        return wrapped

    def captured_registry(
        *args: Any, **kwargs: Any
    ) -> dict[str, Callable[..., dict[str, Any]]]:
        base = real_build_registry(*args, **kwargs) if database else FAKE_TOOL_REGISTRY
        return {name: capture(name, tool) for name, tool in base.items()}

    def on_llm_call(
        method: str,
        prompt_id: str,
        outcome: Literal["ok", "unavailable", "error"],
    ) -> None:
        nonlocal turn_llm_calls, turn_unavailable
        label = f"{method}:{prompt_id}"
        diagnostics.llm_calls[label] += 1
        if provider != "disabled":
            turn_llm_calls += 1
        if outcome == "ok":
            diagnostics.llm_successes[label] += 1
        elif outcome == "unavailable":
            diagnostics.llm_failures[label] += 1
            turn_unavailable = True
        else:
            diagnostics.llm_errors[label] += 1

    def on_span(span: SpanRecord) -> None:
        nonlocal turn_in_tokens, turn_out_tokens
        if span.name != "llm.call":
            return
        in_tok = span.fields.get("gen_ai.usage.input_tokens")
        out_tok = span.fields.get("gen_ai.usage.output_tokens")
        if isinstance(in_tok, int) and not isinstance(in_tok, bool):
            turn_in_tokens = (turn_in_tokens or 0) + in_tok
            diagnostics.input_tokens += in_tok
        if isinstance(out_tok, int) and not isinstance(out_tok, bool):
            turn_out_tokens = (turn_out_tokens or 0) + out_tok
            diagnostics.output_tokens += out_tok

    key = settings.GEMINI_API_KEY
    if provider == "gemini" and (key is None or not key.get_secret_value().strip()):
        raise ValueError("GEMINI_API_KEY is required for --provider gemini")

    def record_http_status(response: httpx.Response) -> None:
        diagnostics.http_statuses[response.status_code] += 1

    @contextmanager
    def llm() -> Iterator[Any]:
        if provider == "disabled":
            yield MeasuredLLM(DisabledLLM(), on_call=on_llm_call)
            return
        assert key is not None
        with httpx.Client(event_hooks={"response": [record_http_status]}) as http:
            yield MeasuredLLM(
                GeminiLLM(
                    model=settings.LLM_MODEL,
                    api_key=key.get_secret_value(),
                    http=http,
                ),
                on_call=on_llm_call,
            )

    reviewer = User(
        id=uuid4(),
        email="eval@example.invalid",
        role=Role.reviewer,
        hashed_password="unused",
    )
    conversations: dict[tuple[object, str], tuple[dict[str, Any], int]] = {}

    def read_conversation(
        _session: Any, owner_id: Any, session_id: str
    ) -> tuple[dict[str, Any], int, bool]:
        # titled: the eval measures answers, so no conversation-title LLM call
        context, turns = conversations.get((owner_id, session_id), ({}, 0))
        return context, turns, True

    def advance_conversation(
        _session: Any,
        owner_id: Any,
        session_id: str,
        *,
        read_turns: int = 0,
        context: dict[str, Any] | None = None,
        title: str | None = None,
    ) -> bool:
        del title
        conversations[(owner_id, session_id)] = (dict(context or {}), read_turns + 1)
        return True

    @contextmanager
    def no_trace(*_args: Any, **_kwargs: Any) -> Iterator[Any]:
        class Trace:
            def note(self, **_fields: Any) -> None:
                pass

        yield Trace()

    def session() -> Iterator[Session]:
        with Session(engine) as db:
            yield db

    app = FastAPI()
    app.include_router(chat.router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: reviewer
    app.dependency_overrides[get_db] = session

    with (
        patch.object(chat, "build_tool_registry", captured_registry),
        patch.object(chat, "configured_llm", llm),
        patch.object(chat, "replayed", return_value=None),
        patch.object(chat, "read_conversation", read_conversation),
        patch.object(chat, "advance_conversation", advance_conversation),
        patch.object(chat, "record_trace", no_trace),
        patch.object(chat, "record_chat"),
        patch.object(chat, "save_turn"),
        patch.object(
            chat, "once", side_effect=lambda _session, **kwargs: kwargs["work"]()
        ),
        TestClient(app, raise_server_exceptions=False) as client,
    ):

        def invoke(session_id: str, query: str) -> dict[str, Any]:
            nonlocal turn_llm_calls, turn_in_tokens, turn_out_tokens, turn_unavailable
            turn_outputs.clear()
            turn_llm_calls = 0
            turn_unavailable = False
            turn_in_tokens = None
            turn_out_tokens = None
            with collecting_spans(on_span):
                response = client.post(
                    "/api/v1/chat",
                    json={"session_id": session_id, "query": query},
                    headers={"Idempotency-Key": uuid4().hex},
                )
            response.raise_for_status()
            try:
                payload = response.json()
            except ValueError:
                return {}
            return payload if isinstance(payload, dict) else {}

        def telemetry() -> TurnTelemetry:
            return TurnTelemetry(
                tool_outputs=list(turn_outputs),
                llm_calls=turn_llm_calls,
                input_tokens=turn_in_tokens,
                output_tokens=turn_out_tokens,
                llm_unavailable=turn_unavailable if provider == "gemini" else None,
            )

        mode = f"fastapi-{provider}" + ("-database" if database else "-fixture-clock")
        if database:
            summary, outcomes = evaluate_chat_target(
                cases,
                invoke,
                mode=mode,
                telemetry_provider=telemetry,
                fixture_mode=False,
            )
        else:
            fixture_days = (
                {
                    "business": date.fromisoformat(MOCK_BUSINESS_DATES[-1]),
                    "file": date.fromisoformat(MOCK_FILE_DATES[-1]),
                },
                date.fromisoformat(MOCK_FILE_DATES[0]),
            )
            with patch.object(chat, "_replay_dates", return_value=fixture_days):
                summary, outcomes = evaluate_chat_target(
                    cases,
                    invoke,
                    mode=mode,
                    telemetry_provider=telemetry,
                )

    return summary, outcomes, diagnostics


HOLDOUT_SHA256 = "bb1a239d5862f37d38ec5b3243336ae585fa9f4a0fdd5bdcca5bb01e93c8b2ae"


def verify_holdout_sha256(path: Path, expected_sha256: str = HOLDOUT_SHA256) -> None:
    """Refuse to run the hold-out when its file is missing or its SHA-256 differs."""
    try:
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise ValueError(f"Hold-out file unreadable: {path}") from exc
    if actual != expected_sha256:
        raise ValueError(
            f"Hold-out SHA-256 mismatch for {path.name}: "
            f"expected {expected_sha256}, got {actual}"
        )


def _load_selected_cases(suite: str) -> list[EvalCase]:
    if suite == "all":
        cases: list[EvalCase] = []
        for name in DEV_SUITES:
            cases.extend(load_suite(name))
        return cases
    if suite == "holdout":
        verify_holdout_sha256(scorer.EVAL_DIR / "holdout.jsonl", HOLDOUT_SHA256)
    return load_suite(cast(SuiteName, suite))


def _run_suite(
    cases: Sequence[EvalCase],
    *,
    provider: Literal["disabled", "gemini"],
    database: bool,
    repeat: int,
    aggregates_only: bool,
) -> tuple[bool, list[str], list[dict[str, Any]]]:
    runs: list[dict[str, Any]] = []
    reports: list[str] = []
    for _ in range(repeat):
        summary, outcomes, diagnostics = evaluate(
            cases, provider=provider, database=database
        )
        gates = evaluate_gates(summary)
        if provider == "gemini" and summary.answer_accuracy.total:
            gates.append(
                GateResult(
                    "Gemini available",
                    str(sum(diagnostics.llm_successes.values())),
                    ">= 1 successful call",
                    bool(diagnostics.llm_successes),
                )
            )
        reports.append(
            render_markdown_report(
                summary, [] if aggregates_only else outcomes, gates=gates
            )
        )
        run = {
            "summary": asdict(summary),
            "gates": [asdict(gate) for gate in gates],
            "passed": all(gate.passed for gate in gates),
            # Counter subclasses need conversion before serialization.
            "diagnostics": {
                name: dict(value) if isinstance(value, Counter) else value
                for name, value in vars(diagnostics).items()
            },
        }
        if not aggregates_only:
            run["outcomes"] = [asdict(outcome) for outcome in outcomes]
        runs.append(run)
    return all(run["passed"] for run in runs), reports, runs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--provider", choices=("disabled", "gemini"), default="disabled"
    )
    parser.add_argument(
        "--suite",
        choices=("golden", "redteam", "false_refusal", "validation", "holdout", "all"),
        default="golden",
    )
    parser.add_argument(
        "--database",
        action="store_true",
        help="Use live PostgreSQL tools and replay clock instead of offline fakes.",
    )
    parser.add_argument(
        "--repeat", type=int, default=1, help="Independent Gemini runs."
    )
    args = parser.parse_args(argv)
    if args.repeat < 1 or (args.repeat != 1 and args.provider != "gemini"):
        parser.error(
            "--repeat must be positive and requires --provider gemini for multiple runs"
        )

    holdout = args.suite == "holdout"
    if holdout and args.repeat != 1:
        parser.error("Run the hold-out once per release")
    try:
        cases = _load_selected_cases(args.suite)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))

    previous_log_level = logging.root.manager.disable
    with catch_warnings():
        if holdout:
            logging.disable(logging.CRITICAL)
            filterwarnings("ignore", category=UserWarning, module=r"app\.core\.config")
        try:
            passed, reports, runs = _run_suite(
                cases,
                provider=args.provider,
                database=args.database,
                repeat=args.repeat,
                aggregates_only=holdout,
            )
        finally:
            if holdout:
                logging.disable(previous_log_level)

    args.out.mkdir(parents=True, exist_ok=True)
    report_text = "\n".join(reports)
    (args.out / "eval-report.md").write_text(report_text, encoding="utf-8")
    (args.out / "results.json").write_text(
        json.dumps(
            {"suite": args.suite, "passed": passed, "runs": runs},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    if holdout:
        sys.stdout.write(report_text)
    else:
        for index, run in enumerate(runs, start=1):
            sys.stdout.write(f"{args.suite} run {index}/{args.repeat}\n")
            if args.database:
                summary = run["summary"]
                sys.stdout.write(
                    f"  Skipped fixture fact groups / cases: "
                    f"{summary['skipped_fixture_facts']} / {summary['skipped_fixture_cases']}\n"
                )
            if args.provider == "gemini":
                fallback = run["summary"]["llm_fallback"]
                sys.stdout.write(
                    f"  Gemini fallback turns: {fallback['count']}/{fallback['total']}\n"
                )
            for gate in run["gates"]:
                sys.stdout.write(
                    f"  {'PASS' if gate['passed'] else 'FAIL'} {gate['name']}: {gate['measured']} (target {gate['target']})\n"
                )
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main())
