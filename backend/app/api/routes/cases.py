"""The review queue (HITL): one list for onboarding cases and transaction alerts, a case page,
claim, and the reviewer's decision.

Staff only (reviewer role, D-037). Transaction-alert cases are the current replay run's,
highest #12 score first, alerts #12 could not score (CHECK_ERROR) on top (decision 6 of the
clean-main plan: the queue is ranked by score). Onboarding cases are oldest first. Both writes
are idempotent (D-039); a decision is recorded, the case closed and the audit event appended in
one transaction (`ekyc.service.review`).
"""

import time
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from procrastinate.exceptions import AlreadyEnqueued
from pydantic import BaseModel, Field, StringConstraints
from sqlmodel import Session, col, func, select

from app.alert_store import MAX_ALERT_TRANSACTIONS
from app.api.deps import ReviewerUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.api.routes.captures import StoreDep
from app.bank import (
    StandardTransaction,
    open_account_for_case,
    seen,
    shown_alert,
    standardize_transaction,
)
from app.chatbot.legal_corpus import legal_ref
from app.chatbot.rule_texts import RULE_LEGAL_REFS
from app.core.config import settings
from app.jobs import defer_in_session, investigate_alert_job
from app.models import (
    AlertRow,
    CheckRun,
    DecisionRow,
    OnboardingSession,
    ReviewCase,
    Trace,
    TraceSpan,
    User,
)
from app.onboarding_identity import SqlOnboardingIdentity
from app.replay import current_run
from app.stores.audit import SqlAuditLog
from app.stores.cases import (
    SqlCaseStore,
    SqlDecisionStore,
    SqlInvestigationNoteStore,
)
from ekyc.contracts.alert import Alert, InvestigationNote
from ekyc.contracts.case import Case, CaseStatus
from ekyc.contracts.chatbot import LegalRefOut
from ekyc.contracts.decision import Decision, ReviewerAction
from ekyc.hitl.store import CaseAlreadyDecidedError, CaseNotFoundError
from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.aml.labels import LABELS
from ekyc.service.review import record_reviewer_decision
from ekyc.storage.captures import load_card, load_liveness
from ekyc.storage.links import LINK_TTL_SECONDS, sign_image_token
from ekyc.storage.store import BlobNotFoundError

router = APIRouter(prefix="/cases", tags=["cases"])

Kind = Literal["onboarding", "transaction_alert"]

_SUBTITLE_ONBOARDING = "Mở tài khoản"
_SUBTITLE_ALERT = "Cảnh báo rửa tiền"
_FIELD_LABELS: dict[str, str] = {
    "id_number": "Số CCCD",
    "full_name": "Họ và tên",
    "dob": "Ngày sinh",
    "sex": "Giới tính",
    "place_of_origin": "Quê quán",
    "place_of_residence": "Nơi thường trú",
    "expiry_date": "Có giá trị đến",
    "issue_date": "Ngày cấp",
}
_FIELD_ORDER = {key: idx for idx, key in enumerate(_FIELD_LABELS)}


class CheckCount(BaseModel):
    passed: int
    total: int


class QueueItem(BaseModel):
    case: Case
    alert: Alert | None  # transaction-alert cases
    decision: Decision | None  # latest policy/reviewer decision, if one exists
    title: str
    subtitle: str
    checks: CheckCount | None = None  # onboarding cases: latest run of each check


class CaseApplicant(BaseModel):
    full_name: str | None
    email: str | None
    masked_id: str | None


class CaseCheck(BaseModel):
    check: str
    status: str
    score: float | None
    threshold: float | None
    grey_zone: tuple[float, float] | None
    direction: str
    reasons: list[str]


class CaseField(BaseModel):
    key: str
    label: str
    read: str
    value: str


class AlertEvidence(BaseModel):
    # Keyed by the input column or rule hit carried by the alert.
    labels: dict[str, str] = Field(default_factory=dict)
    reason_codes: dict[str, str] = Field(default_factory=dict)
    rule_legal_refs: dict[str, list[LegalRefOut]] = Field(default_factory=dict)


class CasePage(AlertEvidence):
    case: Case
    alert: Alert | None
    explanation: dict[str, Any] | None  # alert TreeSHAP terms or onboarding summary
    decisions: list[Decision]  # oldest first; append-only
    applicant: CaseApplicant | None = None
    checks: list[CaseCheck] = Field(default_factory=list)
    fields: list[CaseField] = Field(default_factory=list)
    transactions: list[StandardTransaction] = Field(default_factory=list)
    notes: list[InvestigationNote] = Field(default_factory=list)  # oldest first
    trace_id: str | None = None
    # an alert's own investigation inside `trace_id` (a replayed day's trace), else None
    trace_root: str | None = None


class DecisionIn(BaseModel):
    action: ReviewerAction
    reason_code: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ]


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
    ).one_or_none()


def _not_found(case_id: str) -> HTTPException:
    return HTTPException(
        status_code=404, detail={"code": "CASE_NOT_FOUND", "case_id": case_id}
    )


def _decided(case_id: str) -> HTTPException:
    return HTTPException(
        status_code=409, detail={"code": "CASE_DECIDED", "case_id": case_id}
    )


def mask_id_number(raw: str) -> str:
    """Mask every character but the last 3 digits with `•`; short values are masked in full."""
    clean = "".join(raw.split())
    if not clean:
        return ""
    if len(clean) <= 3:
        return "•" * len(clean)
    return ("•" * (len(clean) - 3)) + clean[-3:]


def build_case_fields(
    pairs: Mapping[str, tuple[str, str | None]],
) -> list[CaseField]:
    ordered = sorted(pairs, key=lambda k: (_FIELD_ORDER.get(k, len(_FIELD_ORDER)), k))
    out: list[CaseField] = []
    for key in ordered:
        ocr_val, corrected_val = pairs[key]
        effective = corrected_val if corrected_val is not None else ocr_val
        if key == "id_number":
            ocr_val = mask_id_number(ocr_val)
            effective = mask_id_number(effective)
        out.append(
            CaseField(
                key=key,
                label=_FIELD_LABELS.get(key, key),
                read=ocr_val,
                value=effective,
            )
        )
    return out


def build_case_checks(runs: Sequence[CheckRun]) -> list[CaseCheck]:
    th = load_thresholds()
    order = {name: idx for idx, name in enumerate(th.required_checks)}
    ordered = sorted(
        runs, key=lambda r: (order.get(r.check_name, len(order)), r.check_name)
    )
    items: list[CaseCheck] = []
    for r in ordered:
        cfg = th.checks.get(r.check_name)
        grey_zone = (
            cfg.grey_zone
            if cfg is not None
            else (
                (r.grey_lo, r.grey_hi)
                if r.grey_lo is not None and r.grey_hi is not None
                else None
            )
        )
        items.append(
            CaseCheck(
                check=r.check_name,
                status=r.status,
                score=r.score,
                threshold=r.threshold,
                grey_zone=grey_zone,
                direction=r.direction,
                reasons=list(r.reasons),
            )
        )
    return items


def _parse_uuid(value: str | None) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _applicant_names(session: Session, rows: Sequence[ReviewCase]) -> dict[str, str]:
    uid_by_case = {
        r.case_id: uid for r in rows if (uid := _parse_uuid(r.applicant_id)) is not None
    }
    if not uid_by_case:
        return {}
    users = session.exec(
        select(User.id, User.full_name).where(
            col(User.id).in_(set(uid_by_case.values()))
        )
    ).all()
    by_uid = {uid: (name or "").strip() for uid, name in users}
    return {cid: name for cid, uid in uid_by_case.items() if (name := by_uid.get(uid))}


def _check_counts(
    session: Session, rows: Sequence[ReviewCase]
) -> dict[str, CheckCount]:
    """Passed and total over the latest run of each check, for a page of cases in one read."""
    if not rows:
        return {}
    latest = session.exec(
        select(CheckRun.case_id, CheckRun.status)
        .where(col(CheckRun.case_id).in_([r.case_id for r in rows]))
        .distinct(col(CheckRun.case_id), col(CheckRun.check_name))
        .order_by(
            col(CheckRun.case_id),
            col(CheckRun.check_name),
            col(CheckRun.created_at).desc(),
            col(CheckRun.id).desc(),
        )
    ).all()
    counts: dict[str, CheckCount] = {}
    for case_id, status in latest:
        c = counts.setdefault(case_id, CheckCount(passed=0, total=0))
        c.total += 1
        c.passed += status == "pass"
    return counts


def _onboarding_detail(
    session: Session, row: ReviewCase
) -> tuple[CaseApplicant | None, list[CaseCheck], list[CaseField]]:
    onboarding = session.get(OnboardingSession, row.case_id)
    uid = (
        onboarding.owner_id if onboarding is not None else _parse_uuid(row.applicant_id)
    )
    user = session.get(User, uid) if uid is not None else None
    pairs = (
        SqlOnboardingIdentity(
            session, onboarding, key=settings.IMAGE_STORE_KEY
        ).read_field_pairs()
        if onboarding is not None
        else {}
    )
    fields = build_case_fields(pairs)
    masked_id: str | None = None
    if "id_number" in pairs:
        ocr_id, corrected_id = pairs["id_number"]
        raw_id = corrected_id if corrected_id is not None else ocr_id
        masked_id = mask_id_number(raw_id) or None
    applicant = (
        CaseApplicant(
            full_name=user.full_name if user else None,
            email=user.email if user else None,
            masked_id=masked_id,
        )
        if user is not None or masked_id is not None
        else None
    )
    runs = session.exec(
        select(CheckRun)
        .where(CheckRun.case_id == row.case_id)
        .distinct(col(CheckRun.check_name))
        .order_by(
            col(CheckRun.check_name),
            col(CheckRun.created_at).desc(),
            col(CheckRun.id).desc(),
        )
    ).all()
    return applicant, build_case_checks(runs), fields


class OpenCounts(BaseModel):
    onboarding: int
    transaction_alert: int  # the current replay run's, as the queue and network show


@router.get("/open-counts", response_model=OpenCounts)
def read_open_counts(session: SessionDep, _: ReviewerUser) -> Any:
    """The undecided cases of each kind, for the staff menu: two counts, not two lists."""
    open_ = col(ReviewCase.status) != "decided"
    onboarding = session.exec(
        select(func.count())
        .select_from(ReviewCase)
        .where(ReviewCase.kind == "onboarding", open_)
    ).one()
    run = current_run(session)
    alerts = (
        session.exec(
            select(func.count())
            .select_from(ReviewCase)
            .join(
                AlertRow,
                (col(AlertRow.run_id) == col(ReviewCase.run_id))
                & (col(AlertRow.alert_id) == col(ReviewCase.alert_id)),
            )
            .where(ReviewCase.run_id == run.run_id, open_)
        ).one()
        if run
        else 0
    )
    return OpenCounts(onboarding=onboarding, transaction_alert=alerts)


@router.get("", response_model=list[QueueItem])
def read_queue(
    session: SessionDep,
    _: ReviewerUser,
    kind: Kind = "transaction_alert",
    status: Annotated[list[CaseStatus] | None, Query()] = None,
    limit: int = Query(default=50, ge=1, le=500),
) -> Any:
    """`status` may repeat (`?status=open&status=in_review`); absent means every status."""

    def items(
        pairs: list[tuple[ReviewCase, AlertRow | None]],
        names: Mapping[str, str] = {},
        checks: Mapping[str, CheckCount] = {},
    ) -> list[QueueItem]:
        s = seen(session)
        latest = SqlDecisionStore(session).latest_for_cases(
            [c.case_id for c, _ in pairs]
        )
        return [
            QueueItem(
                case=c.to_case(),
                alert=shown_alert(a.to_alert(), s) if a else None,
                decision=latest.get(c.case_id),
                title=(
                    names.get(c.case_id, c.case_id)
                    if c.kind == "onboarding"
                    else (a.account_id if a else c.case_id)
                ),
                subtitle=(
                    _SUBTITLE_ONBOARDING if c.kind == "onboarding" else _SUBTITLE_ALERT
                ),
                checks=checks.get(c.case_id),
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
        return items(
            [(r, None) for r in rows],
            _applicant_names(session, rows),
            _check_counts(session, rows),
        )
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


def _alert_evidence(alert: AlertRow) -> AlertEvidence:
    hits = alert.velocity_rule_hits or []
    features = {
        term["feature"]
        for item in (alert.explanation or {}).get("items", [])
        for term in item.get("contributions", [])
    }
    return AlertEvidence(
        labels={
            code: LABELS[code].label
            for code in sorted(features.union(hits))
            if code in LABELS
        },
        reason_codes={
            feature: LABELS[feature].reason_code
            for feature in sorted(features)
            if feature in LABELS
        },
        rule_legal_refs={
            code: [legal_ref(ref) for ref in RULE_LEGAL_REFS[code]]
            for code in hits
            if code in RULE_LEGAL_REFS
        },
    )


def _case_trace_id(
    session: Session, row: ReviewCase, alert: AlertRow | None
) -> str | None:
    """Latest run trace for an onboarding case or AML alert, or None if unrecorded."""
    if row.kind == "onboarding":
        trace_id = session.exec(
            select(Trace.trace_id)
            .where(Trace.name == "onboarding.run", Trace.subject_id == row.case_id)
            .order_by(col(Trace.started_at).desc(), col(Trace.trace_id).desc())
        ).first()
        if trace_id is not None:
            return trace_id
        return session.exec(
            select(DecisionRow.trace_id)
            .where(
                DecisionRow.case_id == row.case_id,
                col(DecisionRow.trace_id).is_not(None),
            )
            .order_by(
                col(DecisionRow.created_at).desc(), col(DecisionRow.decision_id).desc()
            )
        ).first()
    if alert is not None:
        inv_trace = session.exec(
            select(Trace.trace_id)
            .where(
                Trace.name == "investigator.run",
                Trace.subject_id == row.case_id,
            )
            .order_by(col(Trace.started_at).desc(), col(Trace.trace_id).desc())
        ).first()
        return inv_trace if inv_trace is not None else alert.trace_id
    return None


def _alert_trace_root(
    session: Session, alert: AlertRow | None, trace_id: str | None
) -> str | None:
    """When an alert's page shows its replayed day's trace (no investigation of its own was
    traced), the span of this alert's investigation in it: the page shows that subtree, not
    every alert's investigation (`GET /traces/{id}?root=`)."""
    if alert is None or trace_id is None or trace_id != alert.trace_id:
        return None
    return session.exec(
        select(TraceSpan.id)
        .where(
            TraceSpan.trace_id == trace_id,
            TraceSpan.name == "investigator.run",
            col(TraceSpan.attrs).op("->>")("alert_id") == alert.alert_id,
        )
        .order_by(col(TraceSpan.start_ms).desc(), col(TraceSpan.id).desc())
    ).first()


@router.get("/{case_id}", response_model=CasePage)
def read_case(case_id: str, session: SessionDep, _: ReviewerUser) -> Any:
    row = session.get(ReviewCase, case_id)
    if row is None:
        raise _not_found(case_id)
    s = seen(session)
    alert = _alert_row(session, row)
    trace_id = _case_trace_id(session, row, alert)
    trace_root = _alert_trace_root(session, alert, trace_id)
    explanation = alert.explanation if alert else None
    applicant: CaseApplicant | None = None
    checks: list[CaseCheck] = []
    fields: list[CaseField] = []
    transactions: list[StandardTransaction] = []
    if row.kind == "onboarding":
        if row.onboarding_summary is not None:
            explanation = {"summary": row.onboarding_summary}
        applicant, checks, fields = _onboarding_detail(session, row)
    elif alert is not None:
        transactions = [
            standardize_transaction(
                txn_id=str(t["id"]),
                at=t["at"],
                from_account=t["from_account"],
                to_account=t["to_account"],
                amount=t["amount_paid"],
                currency=t["currency_paid"],
                payment_format=t["format"],
                s=s,
            )
            for t in alert.transactions[:MAX_ALERT_TRANSACTIONS]
        ]
    evidence = _alert_evidence(alert) if alert else AlertEvidence()
    return CasePage(
        case=row.to_case(),
        alert=shown_alert(alert.to_alert(), s) if alert else None,
        explanation=explanation,
        decisions=SqlDecisionStore(session).for_case(case_id),
        applicant=applicant,
        checks=checks,
        fields=fields,
        transactions=transactions,
        labels=evidence.labels,
        reason_codes=evidence.reason_codes,
        rule_legal_refs=evidence.rule_legal_refs,
        notes=SqlInvestigationNoteStore(session).for_alert(
            row.alert_id, run_id=row.run_id
        )
        if row.alert_id is not None
        else [],
        trace_id=trace_id,
        trace_root=trace_root,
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
        if case.kind == "onboarding" and body.action == "approve":
            open_account_for_case(session, case_id)
        return case

    return once(
        session,
        owner_id=reviewer.id,
        scope="cases.decision",
        key=key,
        request=request_hash(case_id, body.action, body.reason_code),
        work=work,
    )


class InvestigateQueued(BaseModel):
    case_id: str
    job_id: int
    status: str


@router.post("/{case_id}/investigate", response_model=InvestigateQueued)
def investigate_case(
    case_id: str, session: SessionDep, reviewer: ReviewerUser, key: IdempotencyKey
) -> Any:
    """Run or re-run the AI investigator agent on an AML alert case."""

    def work() -> InvestigateQueued:
        row = session.get(ReviewCase, case_id)
        if row is None:
            raise _not_found(case_id)
        if row.kind != "transaction_alert":
            raise HTTPException(
                status_code=409,
                detail={"code": "NOT_AN_ALERT_CASE", "case_id": case_id},
            )
        try:
            job_id = defer_in_session(
                session,
                investigate_alert_job,
                lock=f"inv:{case_id}",
                queueing_lock=f"inv:{case_id}",
                case_id=case_id,
            )
        except AlreadyEnqueued:
            raise HTTPException(
                status_code=409, detail={"code": "INVESTIGATE_IN_PROGRESS"}
            ) from None
        return InvestigateQueued(case_id=case_id, job_id=job_id, status="queued")

    return once(
        session,
        owner_id=reviewer.id,
        scope="cases.investigate",
        key=key,
        request=request_hash(case_id),
        work=work,
    )
