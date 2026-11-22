"""HITL store protocols (`CaseStore`, `DecisionStore`, `InvestigationNoteStore`) and in-memory
reference stores for contract tests.

Every concrete store (`app.stores.cases`) is held to the same semantics. Domain errors keep
the HTTP layer thin and deterministic.
"""

import uuid
from datetime import datetime
from typing import Literal, Protocol

from ekyc.contracts.alert import InvestigationNote
from ekyc.contracts.case import Case, CaseStatus
from ekyc.contracts.decision import Decision


class CaseNotFoundError(LookupError):
    """Raised when a HITL operation names a `case_id` that does not exist."""


class CaseAlreadyDecidedError(ValueError):
    """Raised when trying to claim or decide a case whose status is already `decided`."""


class CaseStore(Protocol):
    def open_for_alert(
        self, *, run_id: str, alert_id: str, opened_at: datetime
    ) -> tuple[Case, bool]:
        """Idempotently open a transaction-alert review case for `(run_id, alert_id)`.
        Returns `(case, created)`."""
        ...

    def open_for_applicant(
        self, *, case_id: str, applicant_id: str, opened_at: datetime
    ) -> Case:
        """Open an onboarding review case for `case_id` / `applicant_id` (idempotent if
        already open for the same `applicant_id`)."""
        ...

    def get(self, case_id: str) -> Case | None: ...

    def list_queue(
        self,
        *,
        kind: Literal["onboarding", "transaction_alert"] | None = None,
        status: CaseStatus | None = None,
    ) -> list[Case]: ...

    def claim(self, case_id: str, reviewer_id: str) -> Case:
        """Move case to `in_review` and set `assigned_to`. Refuses missing or decided."""
        ...

    def mark_decided(self, case_id: str, decision_id: str) -> Case:
        """Move case to `decided` and link `decision_id`. Refuses missing or decided."""
        ...


class DecisionStore(Protocol):
    """Append-only log of policy and reviewer decisions."""

    def record(
        self,
        decision: Decision,
        *,
        decision_id: str | None = None,
        trace_id: str | None = None,  # the run that produced it: links to its checks
    ) -> str: ...

    def get(self, decision_id: str) -> Decision | None: ...

    def for_case(self, case_id: str) -> list[Decision]: ...


class InvestigationNoteStore(Protocol):
    """Append-only log of AI investigator notes attached to alerts."""

    def add(
        self, note: InvestigationNote, *, run_id: str | None = None
    ) -> InvestigationNote: ...

    def for_alert(
        self, alert_id: str, *, run_id: str | None = None
    ) -> list[InvestigationNote]: ...


class InMemoryCaseStore:
    def __init__(self) -> None:
        self._cases: dict[str, Case] = {}
        self._by_alert: dict[tuple[str, str], str] = {}

    def open_for_alert(
        self, *, run_id: str, alert_id: str, opened_at: datetime
    ) -> tuple[Case, bool]:
        key = (run_id, alert_id)
        if key in self._by_alert:
            return self._cases[self._by_alert[key]], False
        case = Case(
            case_id=f"case-{uuid.uuid4().hex[:16]}",
            kind="transaction_alert",
            status="open",
            opened_at=opened_at,
            alert_id=alert_id,
        )
        self._cases[case.case_id] = case
        self._by_alert[key] = case.case_id
        return case, True

    def open_for_applicant(
        self, *, case_id: str, applicant_id: str, opened_at: datetime
    ) -> Case:
        existing = self._cases.get(case_id)
        if existing is not None:
            if existing.kind == "onboarding" and existing.applicant_id == applicant_id:
                return existing
            raise ValueError(f"case {case_id!r} already exists for another target")
        case = Case(
            case_id=case_id,
            kind="onboarding",
            status="open",
            opened_at=opened_at,
            applicant_id=applicant_id,
        )
        self._cases[case.case_id] = case
        return case

    def get(self, case_id: str) -> Case | None:
        return self._cases.get(case_id)

    def list_queue(
        self,
        *,
        kind: Literal["onboarding", "transaction_alert"] | None = None,
        status: CaseStatus | None = None,
    ) -> list[Case]:
        items = [
            c
            for c in self._cases.values()
            if (kind is None or c.kind == kind)
            and (status is None or c.status == status)
        ]
        return sorted(items, key=lambda c: (c.opened_at, c.case_id))

    def claim(self, case_id: str, reviewer_id: str) -> Case:
        if not reviewer_id.strip():
            raise ValueError("reviewer_id must not be empty")
        case = self._cases.get(case_id)
        if case is None:
            raise CaseNotFoundError(case_id)
        if case.status == "decided":
            raise CaseAlreadyDecidedError(case_id)
        updated = case.model_copy(
            update={"status": "in_review", "assigned_to": reviewer_id}
        )
        self._cases[case_id] = updated
        return updated

    def mark_decided(self, case_id: str, decision_id: str) -> Case:
        case = self._cases.get(case_id)
        if case is None:
            raise CaseNotFoundError(case_id)
        if case.status == "decided":
            raise CaseAlreadyDecidedError(case_id)
        updated = case.model_copy(
            update={"status": "decided", "decision_id": decision_id}
        )
        self._cases[case_id] = updated
        return updated


class InMemoryDecisionStore:
    def __init__(self) -> None:
        self._decisions: dict[str, Decision] = {}

    def record(
        self,
        decision: Decision,
        *,
        decision_id: str | None = None,
        trace_id: str | None = None,
    ) -> str:
        did = decision_id or f"dec-{uuid.uuid4().hex[:16]}"
        if did in self._decisions:
            raise ValueError(f"decision {did!r} already recorded")
        self._decisions[did] = decision
        return did

    def get(self, decision_id: str) -> Decision | None:
        return self._decisions.get(decision_id)

    def for_case(self, case_id: str) -> list[Decision]:
        return [d for d in self._decisions.values() if d.case_id == case_id]


class InMemoryInvestigationNoteStore:
    def __init__(self) -> None:
        self._notes: list[tuple[str | None, InvestigationNote]] = []
        self._ids: set[str] = set()

    def add(
        self, note: InvestigationNote, *, run_id: str | None = None
    ) -> InvestigationNote:
        if note.note_id in self._ids:
            raise ValueError(f"investigation note {note.note_id!r} already exists")
        self._ids.add(note.note_id)
        self._notes.append((run_id, note))
        return note

    def for_alert(
        self, alert_id: str, *, run_id: str | None = None
    ) -> list[InvestigationNote]:
        return [
            note
            for r, note in self._notes
            if note.alert_id == alert_id and (run_id is None or r == run_id)
        ]
