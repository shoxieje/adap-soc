"""The onboarding run as the app runs it: one submitted session, checks #1-#10 through the
graph, policy, and what the outcome leaves behind.

`finish` is the only code that decides a session. The job queue serializes by case id; it runs
`ekyc.service.onboarding.run_onboarding` on the session's captures, and in the caller's
transaction writes: the check runs, the policy `Decision` (with the run's trace id), a review
case when the outcome is AMBER or RED, the audit event, and the session's new status. The
worker commits those first, then renders and stores a staff summary in a short transaction. A
session that is not `submitted` is left alone, so a retried job changes nothing.

Statuses: `submitted` (waiting for the worker), `retake` (R1b: send the card again),
`approved` (GREEN), `in_review` (AMBER or RED: a reviewer decides; the applicant is never told
why, anti-probing).
"""

from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection
from psycopg.rows import dict_row
from sqlalchemy import update
from sqlmodel import Session, col, select

from app.check_runs import SqlCheckRunRecorder
from app.core.config import settings
from app.face_index import SqlFaceIndex
from app.live_review import notify_case
from app.llm import configured_llm
from app.models import (
    Capture,
    CheckRun,
    DecisionRow,
    OnboardingSession,
    ReviewCase,
    get_datetime_utc,
)
from app.onboarding_identity import SqlOnboardingIdentity
from app.stores.audit import SqlAuditLog
from app.stores.cases import SqlCaseStore, SqlDecisionStore
from ekyc.agent.llm import ObservedLLM
from ekyc.agent.onboarding.checkpoint import onboarding_checkpoint_serializer
from ekyc.agent.onboarding.explainer import explain_review
from ekyc.contracts.check import CheckResult
from ekyc.contracts.decision import Decision
from ekyc.service.onboarding import run_onboarding
from ekyc.trace import trace_scope

SUBMITTED, RETAKE, APPROVED, IN_REVIEW = "submitted", "retake", "approved", "in_review"


@dataclass(frozen=True)
class ReviewExplanationInput:
    case_id: str
    outcome: Literal["AMBER", "RED"]
    results: tuple[CheckResult, ...]


def _conninfo() -> str:
    return str(settings.DATABASE_URL).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )


def _as_of(session: Session, capture_id: str | None) -> date:
    """The day of the card capture: date rules compare to it, never to the clock."""
    capture = session.get(Capture, capture_id) if capture_id else None
    return (capture.created_at if capture else get_datetime_utc()).date()


def finish(session: Session, case_id: str) -> OnboardingSession:
    """Run and decide the submitted session `case_id`. The caller commits."""
    s = session.exec(
        select(OnboardingSession)
        .where(OnboardingSession.case_id == case_id)
        .with_for_update()
    ).one()
    if s.status != SUBMITTED:
        return s
    refs = {
        k: v
        for k, v in {
            "card_front": s.front_capture_id,
            "card_back": s.back_capture_id,
            "liveness_capture": s.liveness_capture_id,
        }.items()
        if v is not None
    }
    key = settings.IMAGE_STORE_KEY
    identity = SqlOnboardingIdentity(session, s, key=key)
    with (
        trace_scope() as trace_id,
        configured_llm() as llm,
        Connection[dict[str, Any]].connect(
            _conninfo(), autocommit=True, prepare_threshold=0, row_factory=dict_row
        ) as conn,
    ):
        result = run_onboarding(
            case_id,
            as_of=_as_of(session, s.front_capture_id),
            card_retakes=s.card_retakes,
            refs=refs,
            llm=llm,
            recorder=SqlCheckRunRecorder(
                session,
                owner_id=s.owner_id,
                source="app",
                key=key,
                on_ocr_recorded=identity.persist_staged,
            ),
            face_index=SqlFaceIndex(
                session, owner_id=s.owner_id, source="app", key=key
            ),
            card_field_sink=identity,
            read_card_fields=identity.read_fields,
            count_attempts=identity.count_attempts,
            checkpointer=PostgresSaver(conn, serde=onboarding_checkpoint_serializer()),
        )
    now = get_datetime_utc()
    payload: dict[str, str | int] = {"case_id": case_id}
    if isinstance(result, Decision):
        decision_id = SqlDecisionStore(session).record(result, trace_id=trace_id)
        s.status = APPROVED if result.outcome == "GREEN" else IN_REVIEW
        s.retake_hint = None
        if s.status == IN_REVIEW:
            SqlCaseStore(session).open_for_applicant(
                case_id=case_id,
                applicant_id=str(s.owner_id),
                opened_at=now,
            )
        payload |= {"outcome": result.outcome, "decision_id": decision_id}
    else:
        s.status, s.card_retakes, s.retake_hint = (
            RETAKE,
            s.card_retakes + 1,
            result.retake_hint or "frame",
        )
        payload |= {"outcome": "retake", "card_retakes": s.card_retakes}
    s.updated_at = now
    session.add(s)
    SqlAuditLog(session).append(
        actor="system:onboarding",
        event_type="onboarding.decided",
        payload=payload,
        trace_id=trace_id,
    )
    session.flush()
    notify_case(session, case_id)
    return s


def pending_review_explanation(
    session: Session, case_id: str
) -> ReviewExplanationInput | None:
    """Load committed evidence for an un-summarized onboarding review case."""
    case = session.get(ReviewCase, case_id)
    if case is None or case.kind != "onboarding" or case.onboarding_summary is not None:
        return None
    decision = session.exec(
        select(DecisionRow)
        .where(DecisionRow.case_id == case_id, DecisionRow.decided_by == "policy")
        .order_by(col(DecisionRow.created_at).desc())
    ).first()
    if decision is None or decision.outcome not in ("AMBER", "RED"):
        return None
    outcome: Literal["AMBER", "RED"] = "AMBER" if decision.outcome == "AMBER" else "RED"
    rows = session.exec(
        select(CheckRun)
        .where(CheckRun.case_id == case_id, CheckRun.trace_id == decision.trace_id)
        .order_by(col(CheckRun.check_name), col(CheckRun.created_at))
    ).all()
    return ReviewExplanationInput(
        case_id=case_id,
        outcome=outcome,
        results=tuple(row.to_check_result() for row in rows),
    )


def render_review_explanation(request: ReviewExplanationInput) -> str:
    """Call the explainer with no database transaction or lock open."""
    with configured_llm() as llm:
        return explain_review(request.results, request.outcome, ObservedLLM(llm))


def save_review_explanation(session: Session, case_id: str, summary: str) -> None:
    """Persist a rendered summary idempotently; the caller commits."""
    session.exec(
        update(ReviewCase)
        .where(
            col(ReviewCase.case_id) == case_id,
            col(ReviewCase.kind) == "onboarding",
            col(ReviewCase.onboarding_summary).is_(None),
        )
        .values(onboarding_summary=summary, updated_at=get_datetime_utc())
    )
    session.flush()
