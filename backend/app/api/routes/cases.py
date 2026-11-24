"""The review queue (HITL): one list for onboarding cases and transaction alerts, a case page,
claim, and the reviewer's decision.

Staff only (reviewer role, D-037). Transaction-alert cases are the current replay run's,
highest #12 score first, alerts #12 could not score (CHECK_ERROR) on top (decision 6 of the
clean-main plan: the queue is ranked by score). Onboarding cases are oldest first. Both writes
are idempotent (D-039); a decision is recorded, the case closed and the audit event appended in
one transaction (`ekyc.service.review`).
"""

import time
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.api.deps import ReviewerUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.api.routes.captures import StoreDep
from app.core.config import settings
from app.models import AlertRow, OnboardingSession, ReviewCase
from app.replay import current_run
from app.stores.audit import SqlAuditLog
from app.stores.cases import (
    SqlCaseStore,
    SqlDecisionStore,
    SqlInvestigationNoteStore,
)
from ekyc.contracts.alert import Alert, InvestigationNote
from ekyc.contracts.case import Case, CaseStatus
from ekyc.contracts.decision import Decision, ReviewerAction
from ekyc.hitl.store import CaseAlreadyDecidedError, CaseNotFoundError
from ekyc.service.review import record_reviewer_decision
from ekyc.storage.captures import load_card, load_liveness
from ekyc.storage.links import LINK_TTL_SECONDS, sign_image_token
from ekyc.storage.store import BlobNotFoundError

router = APIRouter(prefix="/cases", tags=["cases"])

Kind = Literal["onboarding", "transaction_alert"]


class QueueItem(BaseModel):
    case: Case
    alert: Alert | None  # transaction-alert cases
    decision: Decision | None  # latest policy/reviewer decision, if one exists


class CasePage(BaseModel):
    case: Case
    alert: Alert | None
    explanation: dict[str, Any] | None  # alert TreeSHAP terms or onboarding summary
    decisions: list[Decision]  # oldest first; append-only
    notes: list[
        InvestigationNote
    ] = []  # transaction alerts: the investigator's, oldest first


class DecisionIn(BaseModel):
    action: ReviewerAction
    reason_code: str = Field(min_length=1, max_length=64)


ImageKind = Literal["card_front", "card_back", "face"]


class CaseImageLink(BaseModel):
    kind: ImageKind
    url: str
    expires_at: datetime


class CaseImages(BaseModel):
    images: list[CaseImageLink]


def _alert_row(session: Session, row: ReviewCase) -> AlertRow | None:
    if row.alert_id is None:
        return None
    return session.exec(
        select(AlertRow).where(
            AlertRow.run_id == row.run_id, AlertRow.alert_id == row.alert_id
        )
    ).one()


def _not_found(case_id: str) -> HTTPException:
    return HTTPException(
        status_code=404, detail={"code": "CASE_NOT_FOUND", "case_id": case_id}
    )


def _decided(case_id: str) -> HTTPException:
    return HTTPException(
        status_code=409, detail={"code": "CASE_DECIDED", "case_id": case_id}
    )


@router.get("", response_model=list[QueueItem])
def read_queue(
    session: SessionDep,
    _: ReviewerUser,
    kind: Kind = "transaction_alert",
    status: Annotated[list[CaseStatus] | None, Query()] = None,
    limit: int = Query(default=50, ge=1, le=500),
) -> Any:
    """`status` may repeat (`?status=open&status=in_review`); absent means every status."""

    def items(pairs: list[tuple[ReviewCase, AlertRow | None]]) -> list[QueueItem]:
        latest = SqlDecisionStore(session).latest_for_cases(
            [c.case_id for c, _ in pairs]
        )
        return [
            QueueItem(
                case=c.to_case(),
                alert=a.to_alert() if a else None,
                decision=latest.get(c.case_id),
            )
            for c, a in pairs
        ]

    if kind == "onboarding":
        stmt = select(ReviewCase).where(ReviewCase.kind == "onboarding")
        if status is not None:
            stmt = stmt.where(col(ReviewCase.status).in_(status))
        rows = session.exec(
            stmt.order_by(col(ReviewCase.opened_at), col(ReviewCase.case_id)).limit(
                limit
            )
        ).all()
        return items([(r, None) for r in rows])
    run = current_run(session)
    if run is None:
        return []
    alert_stmt = (
        select(ReviewCase, AlertRow)
        .join(
            AlertRow,
            (col(AlertRow.run_id) == col(ReviewCase.run_id))
            & (col(AlertRow.alert_id) == col(ReviewCase.alert_id)),
        )
        .where(ReviewCase.run_id == run.run_id)
    )
    if status is not None:
        alert_stmt = alert_stmt.where(col(ReviewCase.status).in_(status))
    pairs = session.exec(
        alert_stmt.order_by(
            col(AlertRow.score).desc().nulls_first(), col(ReviewCase.case_id)
        ).limit(limit)
    ).all()
    return items([(c, a) for c, a in pairs])


@router.get("/{case_id}", response_model=CasePage)
def read_case(case_id: str, session: SessionDep, _: ReviewerUser) -> Any:
    row = session.get(ReviewCase, case_id)
    if row is None:
        raise _not_found(case_id)
    alert = _alert_row(session, row)
    explanation = alert.explanation if alert else None
    if row.kind == "onboarding" and row.onboarding_summary is not None:
        explanation = {"summary": row.onboarding_summary}
    return CasePage(
        case=row.to_case(),
        alert=alert.to_alert() if alert else None,
        explanation=explanation,
        decisions=SqlDecisionStore(session).for_case(case_id),
        notes=SqlInvestigationNoteStore(session).for_alert(
            row.alert_id, run_id=row.run_id
        )
        if row.alert_id is not None
        else [],
    )


@router.get("/{case_id}/images", response_model=CaseImages)
def read_case_images(
    case_id: str, session: SessionDep, reviewer: ReviewerUser, store: StoreDep
) -> Any:
    """Mint 60 s signed links for an onboarding case's photos and audit the view."""
    row = session.get(ReviewCase, case_id)
    if row is None:
        raise _not_found(case_id)
    if row.kind != "onboarding":
        raise HTTPException(
            status_code=409,
            detail={"code": "NOT_AN_ONBOARDING_CASE", "case_id": case_id},
        )
    onboarding = session.get(OnboardingSession, case_id)
    refs: list[tuple[ImageKind, str]] = []
    if onboarding is not None:
        wanted: list[tuple[ImageKind, str | None, bool]] = [
            ("card_front", onboarding.front_capture_id, True),
            ("card_back", onboarding.back_capture_id, True),
            ("face", onboarding.liveness_capture_id, False),
        ]
        for kind, capture_id, is_card in wanted:
            if capture_id is None:
                continue
            try:
                ref = (
                    load_card(store, capture_id).image
                    if is_card
                    else load_liveness(store, capture_id).still
                )
            except BlobNotFoundError:
                continue  # erased (retention or a deletion request): no link for it
            refs.append((kind, ref))
    exp = int(time.time()) + LINK_TTL_SECONDS
    expires_at = datetime.fromtimestamp(exp, tz=UTC)
    images = [
        CaseImageLink(
            kind=kind,
            url=(
                f"{settings.API_V1_STR}/images/"
                f"{sign_image_token(key=settings.IMAGE_STORE_KEY, ref=ref, sub=str(reviewer.id), exp=exp)}"
            ),
            expires_at=expires_at,
        )
        for kind, ref in refs
    ]
    SqlAuditLog(session).append(
        actor=f"reviewer:{reviewer.id}",
        event_type="case.images_viewed",
        payload={"case_id": case_id, "kinds": [item.kind for item in images]},
    )
    session.commit()
    return CaseImages(images=images)


@router.post("/{case_id}/claim", response_model=Case)
def claim(
    case_id: str, session: SessionDep, reviewer: ReviewerUser, key: IdempotencyKey
) -> Any:
    """Take the case: it moves to in_review, assigned to the caller. 409 CASE_DECIDED."""

    def work() -> Case:
        try:
            return SqlCaseStore(session).claim(case_id, str(reviewer.id))
        except CaseNotFoundError:
            raise _not_found(case_id) from None
        except CaseAlreadyDecidedError:
            raise _decided(case_id) from None

    return once(
        session,
        owner_id=reviewer.id,
        scope="cases.claim",
        key=key,
        request=request_hash(case_id),
        work=work,
    )


@router.post("/{case_id}/decision", response_model=Case)
def decide(
    case_id: str,
    body: DecisionIn,
    session: SessionDep,
    reviewer: ReviewerUser,
    key: IdempotencyKey,
) -> Any:
    """The reviewer's decision with its reason code; the case closes (`decision_id` set).
    409 CASE_DECIDED."""

    def work() -> Case:
        try:
            case, _, _ = record_reviewer_decision(
                case_id=case_id,
                reviewer_id=str(reviewer.id),
                action=body.action,
                reason_code=body.reason_code,
                cases=SqlCaseStore(session),
                decisions=SqlDecisionStore(session),
                audit=SqlAuditLog(session),
            )
        except CaseNotFoundError:
            raise _not_found(case_id) from None
        except CaseAlreadyDecidedError:
            raise _decided(case_id) from None
        return case

    return once(
        session,
        owner_id=reviewer.id,
        scope="cases.decision",
        key=key,
        request=request_hash(case_id, body.action, body.reason_code),
        work=work,
    )
