"""Postgres SQL stores for HITL cases, decisions, and investigation notes.

None of these methods commits (D-039): the caller owns the transaction boundary.
"""

import uuid
from datetime import datetime
from typing import Literal

from sqlalchemy import text, update
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select

from app.models import (
    AlertRow,
    DecisionRow,
    InvestigationNoteRow,
    ReviewCase,
    get_datetime_utc,
)
from ekyc.contracts.alert import InvestigationNote
from ekyc.contracts.case import Case, CaseStatus
from ekyc.contracts.decision import Decision
from ekyc.hitl.store import CaseAlreadyDecidedError, CaseNotFoundError


class SqlCaseStore:
    def __init__(self, session: Session) -> None:
        self.session = session

    def open_for_alert(
        self, *, run_id: str, alert_id: str, opened_at: datetime
    ) -> tuple[Case, bool]:
        candidate_id = f"case-{uuid.uuid4().hex[:16]}"
        stmt = (
            insert(ReviewCase)
            .values(
                case_id=candidate_id,
                kind="transaction_alert",
                status="open",
                opened_at=opened_at,
                run_id=run_id,
                alert_id=alert_id,
                updated_at=get_datetime_utc(),
            )
            .on_conflict_do_nothing(
                index_elements=["run_id", "alert_id"],
                index_where=text("alert_id IS NOT NULL"),
            )
            .returning(col(ReviewCase.case_id))
        )
        created = self.session.exec(stmt).first() is not None
        row = self.session.exec(
            select(ReviewCase).where(
                ReviewCase.run_id == run_id,
                ReviewCase.alert_id == alert_id,
            )
        ).one()
        self.session.exec(
            update(AlertRow)
            .where(
                col(AlertRow.run_id) == run_id,
                col(AlertRow.alert_id) == alert_id,
                col(AlertRow.case_id).is_distinct_from(row.case_id),
            )
            .values(case_id=row.case_id)
        )
        self.session.flush()
        return row.to_case(), created

    def open_for_applicant(
        self,
        *,
        case_id: str,
        applicant_id: str,
        opened_at: datetime,
    ) -> Case:
        stmt = (
            insert(ReviewCase)
            .values(
                case_id=case_id,
                kind="onboarding",
                status="open",
                opened_at=opened_at,
                applicant_id=applicant_id,
                updated_at=get_datetime_utc(),
            )
            .on_conflict_do_nothing(index_elements=["case_id"])
        )
        self.session.exec(stmt)
        row = self.session.exec(
            select(ReviewCase).where(ReviewCase.case_id == case_id)
        ).one()
        if row.kind != "onboarding" or row.applicant_id != applicant_id:
            raise ValueError(f"case {case_id!r} already exists for another target")
        return row.to_case()

    def get(self, case_id: str) -> Case | None:
        row = self.session.get(ReviewCase, case_id)
        return row.to_case() if row is not None else None

    def list_queue(
        self,
        *,
        kind: Literal["onboarding", "transaction_alert"] | None = None,
        status: CaseStatus | None = None,
    ) -> list[Case]:
        stmt = select(ReviewCase)
        if kind is not None:
            stmt = stmt.where(ReviewCase.kind == kind)
        if status is not None:
            stmt = stmt.where(ReviewCase.status == status)
        stmt = stmt.order_by(col(ReviewCase.opened_at), col(ReviewCase.case_id))
        return [r.to_case() for r in self.session.exec(stmt).all()]

    def claim(self, case_id: str, reviewer_id: str) -> Case:
        if not reviewer_id.strip():
            raise ValueError("reviewer_id must not be empty")
        row = self.session.exec(
            select(ReviewCase).where(ReviewCase.case_id == case_id).with_for_update()
        ).first()
        if row is None:
            raise CaseNotFoundError(case_id)
        if row.status == "decided":
            raise CaseAlreadyDecidedError(case_id)
        row.status = "in_review"
        row.assigned_to = reviewer_id
        row.updated_at = get_datetime_utc()
        self.session.add(row)
        self.session.flush()
        return row.to_case()

    def mark_decided(self, case_id: str, decision_id: str) -> Case:
        row = self.session.exec(
            select(ReviewCase).where(ReviewCase.case_id == case_id).with_for_update()
        ).first()
        if row is None:
            raise CaseNotFoundError(case_id)
        if row.status == "decided":
            raise CaseAlreadyDecidedError(case_id)
        row.status = "decided"
        row.decision_id = decision_id
        row.updated_at = get_datetime_utc()
        self.session.add(row)
        self.session.flush()
        return row.to_case()


class SqlDecisionStore:
    def __init__(self, session: Session) -> None:
        self.session = session

    def record(
        self,
        decision: Decision,
        *,
        decision_id: str | None = None,
        trace_id: str | None = None,
    ) -> str:
        did = decision_id or f"dec-{uuid.uuid4().hex[:16]}"
        if self.session.get(DecisionRow, did) is not None:
            raise ValueError(f"decision {did!r} already recorded")
        # `Decision.label` is derived from the stored trace and flags, so it is part of API
        # output but does not need a duplicated database column.
        payload = decision.model_dump(mode="json", exclude_computed_fields=True)
        row = DecisionRow(decision_id=did, trace_id=trace_id, **payload)
        self.session.add(row)
        self.session.flush()
        return did

    def get(self, decision_id: str) -> Decision | None:
        row = self.session.get(DecisionRow, decision_id)
        return row.to_decision() if row is not None else None

    def for_case(self, case_id: str) -> list[Decision]:
        stmt = (
            select(DecisionRow)
            .where(DecisionRow.case_id == case_id)
            .order_by(col(DecisionRow.created_at), col(DecisionRow.decision_id))
        )
        return [r.to_decision() for r in self.session.exec(stmt).all()]

    def latest_for_cases(self, case_ids: list[str]) -> dict[str, Decision]:
        """The newest decision of each case in one query; a case with none is absent."""
        if not case_ids:
            return {}
        stmt = (
            select(DecisionRow)
            .where(col(DecisionRow.case_id).in_(case_ids))
            .distinct(col(DecisionRow.case_id))
            .order_by(
                col(DecisionRow.case_id),
                col(DecisionRow.created_at).desc(),
                col(DecisionRow.decision_id).desc(),
            )
        )
        return {r.case_id: r.to_decision() for r in self.session.exec(stmt).all()}


class SqlInvestigationNoteStore:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(
        self, note: InvestigationNote, *, run_id: str | None = None
    ) -> InvestigationNote:
        if run_id is None:
            raise ValueError("run_id is required when persisting an investigation note")
        row = InvestigationNoteRow(run_id=run_id, **note.model_dump(mode="json"))
        stored = self.session.exec(
            insert(InvestigationNoteRow)
            .values(row.model_dump())
            .on_conflict_do_nothing(index_elements=["note_id"])
            .returning(col(InvestigationNoteRow.note_id))
        ).first()
        if stored is not None:
            return row.to_note()
        existing = self.session.get(InvestigationNoteRow, note.note_id)
        if existing is None or existing.run_id != run_id or existing.to_note() != note:
            raise ValueError(f"investigation note {note.note_id!r} already exists")
        return note

    def for_alert(
        self, alert_id: str, *, run_id: str | None = None
    ) -> list[InvestigationNote]:
        stmt = select(InvestigationNoteRow).where(
            InvestigationNoteRow.alert_id == alert_id
        )
        if run_id is not None:
            stmt = stmt.where(InvestigationNoteRow.run_id == run_id)
        stmt = stmt.order_by(
            col(InvestigationNoteRow.created_at),
            col(InvestigationNoteRow.note_id),
        )
        return [r.to_note() for r in self.session.exec(stmt).all()]
