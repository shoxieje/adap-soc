"""The onboarding run as the app runs it: one submitted session, checks #1-#10 through the
graph, policy, and what the outcome leaves behind.

`finish` is the only code that decides a session. The job queue serializes by case id; it reads
the submitted session without a lock, runs `ekyc.service.onboarding.run_onboarding` with a
resumable Postgres checkpointer, and commits each `CheckRun` (plus any card fields or face
embedding and `pg_notify`) in its own short transaction the moment that check returns. Only the
final short transaction locks the `OnboardingSession` row `FOR UPDATE`, re-checks that it is
still `submitted` for the same captures, and commits the policy `Decision` (with the run's trace
id), a review case when the outcome is AMBER or RED, the audit event and the session's new
status. The worker then renders and stores a staff summary in a separate short transaction. A
session that is not `submitted` is left alone, so a retried or duplicate runner changes nothing.

Statuses: `submitted` (waiting for the worker), `retake` (R1b: send the card again),
`approved` (GREEN), `in_review` (AMBER or RED: a reviewer decides; the applicant is never told
why, anti-probing).
"""

import uuid
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

import numpy as np
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection
from psycopg.rows import dict_row
from sqlalchemy import update
from sqlmodel import Session, col, select

from app.bank import open_account
from app.check_runs import CommittingCheckRunRecorder
from app.core.config import settings
from app.core.db import engine
from app.face_index import SqlFaceIndex, lock_face_index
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
from app.traces import EXPLAINER_TRACE, record_trace
from ekyc.agent.llm import ObservedLLM
from ekyc.agent.onboarding.checkpoint import onboarding_checkpoint_serializer
from ekyc.agent.onboarding.explainer import explain_review
from ekyc.checks.person.duplicate import Neighbour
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


def _open_session() -> Session:
    return Session(engine, expire_on_commit=False)


def _as_of(session: Session, capture_id: str | None) -> date:
    """The day of the card capture: date rules compare to it, never to the clock."""
    capture = session.get(Capture, capture_id) if capture_id else None
    return (capture.created_at if capture else get_datetime_utc()).date()


class _StagedCardFields:
    """Stages OCR fields in memory so they commit in the same short transaction as #2's CheckRun."""

    def __init__(self, snapshot: OnboardingSession, *, key: str) -> None:
        self._snapshot = snapshot
        self._key = key
        self._staged: tuple[str, dict[str, str], dict[str, float]] | None = None

    def save(
        self,
        *,
        case_id: str,
        capture_id: str,
        fields: Mapping[str, str],
        confidences: Mapping[str, float],
    ) -> None:
        if case_id != self._snapshot.case_id:
            return
        self._staged = (capture_id, dict(fields), dict(confidences))

    def persist_staged(
        self, session: Session, check_run_id: uuid.UUID, *, discard: bool = False
    ) -> None:
        staged = self._staged
        self._staged = None
        if discard or staged is None:
            return
        capture_id, fields, confidences = staged
        identity = SqlOnboardingIdentity(session, self._snapshot, key=self._key)
        identity.save(
            case_id=self._snapshot.case_id,
            capture_id=capture_id,
            fields=fields,
            confidences=confidences,
        )
        identity.persist_staged(check_run_id)


class _LockedFaceIndex:
    """#9's face index for one run. `nearest` opens its own transaction and takes the
    face-index lock (`lock_face_index`); `enrol` writes in that transaction and commits it,
    which releases the lock. From one case's search to its enrolment no other worker's #9
    can search, so two cases with the same face cannot both miss each other. A retried #9
    enrols the same capture again: one row. `close` ends a transaction that #9 left open
    (it failed between the search and the enrolment), without enrolling; the run closes it
    at its end whatever happens (`finish`)."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        owner_id: uuid.UUID,
        source: str,
        key: str,
    ) -> None:
        self._session_factory = session_factory
        self._owner_id = owner_id
        self._source = source
        self._key = key
        self._session: Session | None = None

    def _index(self) -> SqlFaceIndex:
        if self._session is None:
            self._session = self._session_factory()
            lock_face_index(self._session)
        return SqlFaceIndex(
            self._session, owner_id=self._owner_id, source=self._source, key=self._key
        )

    def nearest(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        exclude_case: str,
        id_number: str | None,
    ) -> Neighbour | None:
        self.close()  # a search starts its own transaction
        return self._index().nearest(
            embedding,
            model_version=model_version,
            exclude_case=exclude_case,
            id_number=id_number,
        )

    def enrol(
        self,
        embedding: np.ndarray,
        *,
        model_version: str,
        case_id: str,
        capture_id: str,
        id_number: str | None,
    ) -> None:
        self._index().enrol(
            embedding,
            model_version=model_version,
            case_id=case_id,
            capture_id=capture_id,
            id_number=id_number,
        )
        assert self._session is not None
        self._session.commit()
        self.close()

    def close(self) -> None:
        if self._session is not None:
            self._session.close()  # rolls back whatever was not committed
            self._session = None


def finish(case_id: str) -> OnboardingSession:
    """Run and decide the submitted session `case_id` in short per-check and final transactions."""
    with _open_session() as session:
        snapshot = session.exec(
            select(OnboardingSession).where(OnboardingSession.case_id == case_id)
        ).one()
        as_of = _as_of(session, snapshot.front_capture_id)
        session.expunge(snapshot)
    if snapshot.status != SUBMITTED:
        return snapshot

    refs = {
        k: v
        for k, v in {
            "card_front": snapshot.front_capture_id,
            "card_back": snapshot.back_capture_id,
            "liveness_capture": snapshot.liveness_capture_id,
        }.items()
        if v is not None
    }
    key = settings.IMAGE_STORE_KEY
    card_fields = _StagedCardFields(snapshot, key=key)
    face_index = _LockedFaceIndex(
        _open_session, owner_id=snapshot.owner_id, source="app", key=key
    )

    def on_recorded(tx: Session, row: CheckRun) -> None:
        crashed = row.status == "error" and "CHECK_CRASHED" in row.reasons
        if row.check_name == "ocr":
            card_fields.persist_staged(tx, row.id, discard=crashed)
        elif row.check_name == "duplicate_face":
            face_index.close()

    def read_card_fields() -> dict[str, str]:
        with _open_session() as tx:
            return SqlOnboardingIdentity(tx, snapshot, key=key).read_fields()

    def count_attempts(id_number: str) -> int:
        with _open_session() as tx:
            current = tx.exec(
                select(OnboardingSession).where(OnboardingSession.case_id == case_id)
            ).one()
            count = SqlOnboardingIdentity(tx, current, key=key).count_attempts(
                id_number
            )
            tx.commit()
            return count

    with (
        closing(face_index),  # never leave the face-index lock held
        trace_scope() as trace_id,
        record_trace(
            "onboarding.run", subject_id=case_id, user_id=snapshot.owner_id
        ) as trace_obs,
        configured_llm() as llm,
        Connection[dict[str, Any]].connect(
            _conninfo(), autocommit=True, prepare_threshold=0, row_factory=dict_row
        ) as conn,
    ):
        result = run_onboarding(
            case_id,
            as_of=as_of,
            card_retakes=snapshot.card_retakes,
            refs=refs,
            llm=llm,
            recorder=CommittingCheckRunRecorder(
                _open_session,
                run_key=f"{case_id}/{snapshot.card_retakes}",
                owner_id=snapshot.owner_id,
                source="app",
                key=key,
                on_recorded=on_recorded,
            ),
            face_index=face_index,
            card_field_sink=card_fields,
            read_card_fields=read_card_fields,
            count_attempts=count_attempts,
            checkpointer=PostgresSaver(conn, serde=onboarding_checkpoint_serializer()),
        )
        if isinstance(result, Decision):
            trace_obs.note(outcome=result.outcome)

    with _open_session() as session:
        s = session.exec(
            select(OnboardingSession)
            .where(OnboardingSession.case_id == case_id)
            .with_for_update()
        ).one()
        if (
            s.status != SUBMITTED
            or s.front_capture_id != snapshot.front_capture_id
            or s.back_capture_id != snapshot.back_capture_id
            or s.liveness_capture_id != snapshot.liveness_capture_id
            or s.card_retakes != snapshot.card_retakes
        ):
            session.expunge(s)
            return s
        now = get_datetime_utc()
        payload: dict[str, str | int] = {"case_id": case_id}
        if isinstance(result, Decision):
            decision_id = SqlDecisionStore(session).record(result, trace_id=trace_id)
            s.status = APPROVED if result.outcome == "GREEN" else IN_REVIEW
            s.retake_hint = None
            if s.status == APPROVED:
                open_account(session, s.owner_id)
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
        session.commit()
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
        .where(CheckRun.case_id == case_id)
        .distinct(col(CheckRun.check_name))
        .order_by(
            col(CheckRun.check_name),
            col(CheckRun.created_at).desc(),
            col(CheckRun.id).desc(),
        )
    ).all()
    return ReviewExplanationInput(
        case_id=case_id,
        outcome=outcome,
        results=tuple(row.to_check_result() for row in rows),
    )


def render_review_explanation(request: ReviewExplanationInput) -> str:
    """Call the explainer with no database transaction or lock open. Its trace is a follow-up
    of the case's `onboarding.run`: it carries no outcome, and the overview does not count it
    as a run."""
    with (
        trace_scope(),
        record_trace(EXPLAINER_TRACE, subject_id=request.case_id),
        configured_llm() as llm,
    ):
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
