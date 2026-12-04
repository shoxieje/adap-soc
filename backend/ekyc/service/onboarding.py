"""Onboarding service flow: wires agent, checks, check runs and policy together.

The API routes and `eval/run_batch.py` both call this, so the batch run exercises the same code
path as the deployed app (architecture §8). The agent never imports this module (S-13).
"""

import logging
import threading
from collections.abc import Callable, Mapping
from datetime import date
from functools import cache
from typing import Any, Protocol

from langgraph.checkpoint.base import BaseCheckpointSaver

from ekyc.agent.llm import DisabledLLM, LLMClient, ObservedLLM
from ekyc.agent.onboarding.graph import build_onboarding_graph
from ekyc.checks.attempts import AttemptPattern
from ekyc.checks.base import Check, check_result
from ekyc.checks.document.ocr import CardFieldSink, card_field_sink_scope
from ekyc.checks.person.duplicate import FaceIndex, face_index_scope
from ekyc.checks.registry import ONBOARDING_CHECKS
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.decision import Decision
from ekyc.contracts.thresholds import CheckThreshold, Thresholds
from ekyc.observe import observe
from ekyc.policy.engine import POLICY_CODE_VERSION, DocumentRequest, evaluate
from ekyc.policy.thresholds import load_thresholds, thresholds_fingerprint
from ekyc.trace import trace_scope

log = logging.getLogger("ekyc.checks")


class CheckRunRecorder(Protocol):
    """Where check runs go (the `checkrun` table). One row per check and run, never updated:
    a new run (a retake) is a new row."""

    def record(
        self,
        inp: CheckInput,
        cfg: CheckThreshold,
        result: CheckResult,
        *,
        trace_id: str,
    ) -> CheckResult | None:
        """None when `result` is recorded. A retried job can run a check again whose row
        is already committed (a sibling in its wave failed, or the worker died before the
        checkpoint): then the recorder keeps that row and returns its result, and the run
        goes on with it, so the decision rests on what the table holds."""
        ...


def run_check(
    check: Check,
    inp: CheckInput,
    cfg: CheckThreshold,
    *,
    recorder: CheckRunRecorder | None,
) -> CheckResult:
    """Run one check, log it and record it: the only way the service runs a check.

    A check that raises (a bug, not a `CheckFailure`) becomes an `error` result with
    CHECK_CRASHED, so the case goes to review instead of failing the request. The log lines
    are `observe`'s: no field values and no exception message, only the exception type and
    the file and line where it was raised.
    """
    with observe(
        "check.run", logger=log, case_id=inp.subject_id, check=check.name
    ) as o:
        try:
            result = check.run(inp, cfg)
        except Exception as e:
            o.crashed(e)
            result = check_result(
                check.name,
                cfg,
                o.timer,
                status="error",
                score=None,
                reasons=["CHECK_CRASHED"],
                evidence={},
                model_version="unknown",
            )
        if recorder is not None:
            result = recorder.record(inp, cfg, result, trace_id=o.trace_id) or result
        o.note(  # the result the run goes on with
            check=result.check,
            status=result.status,
            score=result.score,
            latency_ms=result.latency_ms,
            timings_ms=result.timings_ms,
            model_version=result.model_version,
        )
        return result


def run_onboarding(
    case_id: str,
    *,
    as_of: date,
    card_retakes: int,
    review_requested: bool = False,
    refs: Mapping[str, str] | None = None,
    llm: LLMClient | None = None,
    thresholds: Thresholds | None = None,
    recorder: CheckRunRecorder | None = None,
    face_index: FaceIndex | None = None,
    card_field_sink: CardFieldSink | None = None,
    read_card_fields: Callable[[], Mapping[str, str]] | None = None,
    count_attempts: Callable[[str], int] | None = None,
    checkpointer: BaseCheckpointSaver[str] | None = None,
) -> Decision | DocumentRequest:
    """`as_of` is the day of the card capture: the API passes the capture date, the batch
    runner the applicant set's date, so a rerun gives the same outcome on any day.
    `card_retakes` is how many card retakes policy R1b already asked for in this case.
    `refs` are the case's capture ids (`card_front`, `card_back`, `liveness_capture`).
    The identity reader supplies #3/#8/#9/#10 with the current front's OCR fields. The history
    adapter records the ID digest and counts same-ID sessions, without committing.
    `face_index` is where #9 searches and enrols faces (`app.face_index.SqlFaceIndex`);
    without one #9 returns `error`. `checkpointer` keeps the graph state per case (the case id
    is the thread): `PostgresSaver` with `onboarding_checkpoint_serializer()`."""
    th = thresholds if thresholds is not None else load_thresholds()
    observed_llm = ObservedLLM(llm if llm is not None else DisabledLLM())
    attempts = AttemptPattern(
        count_attempts, th.retry_budgets.attempts_per_id_number_24h
    )
    checks: dict[str, Check] = {**ONBOARDING_CHECKS, attempts.name: attempts}

    fields_lock = threading.Lock()

    @cache
    def read_fields_once() -> Mapping[str, str]:
        return read_card_fields() if read_card_fields is not None else {}

    def fields() -> Mapping[str, str]:
        # #3, #8 and #9 start together after #2: one of them reads, the others wait for it
        with fields_lock:
            return read_fields_once()

    def run_one(name: str, subject_id: str) -> CheckResult:
        check_fields = (
            dict(fields())
            if name in {"cccd_rules", "blacklist"}
            else {"id_number": fields().get("id_number", "")}
            if name in {attempts.name, "duplicate_face"}
            else {}
        )
        return run_check(
            checks[name],
            CheckInput(
                subject_id=subject_id,
                as_of=as_of,
                refs=dict(refs or {}),
                fields=check_fields,
            ),
            th.checks[name],
            recorder=recorder,
        )

    graph = build_onboarding_graph(
        check_order=list(checks),
        admission_checks=("capture_quality", "document_type", "quality_gate"),
        prerequisites={
            **{
                name: {"capture_quality", "document_type", "quality_gate"}
                for name in checks
                if name not in {"capture_quality", "quality_gate", "document_type"}
            },
            "document_type": {"capture_quality"},
            "quality_gate": {"capture_quality", "document_type"},
            "cccd_rules": {"capture_quality", "quality_gate", "document_type", "ocr"},
            "blacklist": {"capture_quality", "quality_gate", "document_type", "ocr"},
            "duplicate_face": {
                "capture_quality",
                "quality_gate",
                "document_type",
                "ocr",
            },
            attempts.name: checks.keys() - {attempts.name},
        },
        run_check=run_one,
        llm=observed_llm,
        checkpointer=checkpointer,
    )
    config: dict[str, Any] = {
        "recursion_limit": 100,
        "configurable": {"thread_id": case_id},
    }
    resuming = checkpointer is not None and bool(graph.get_state(config).next)
    with (
        trace_scope(),
        face_index_scope(face_index),
        card_field_sink_scope(card_field_sink),
    ):
        final = graph.invoke(
            None if resuming else {"case_id": case_id, "results": [], "planned": []},
            config=config,
        )
    version = f"{POLICY_CODE_VERSION}+{thresholds_fingerprint(th)[:12]}"
    with observe("policy", policy_version=version) as policy_obs:
        result = evaluate(
            case_id,
            final["results"],
            th,
            card_retakes=card_retakes,
            review_requested=review_requested,
            policy_version=version,
        )
        policy_obs.note(
            outcome=result.outcome if isinstance(result, Decision) else result.kind
        )
    return result
