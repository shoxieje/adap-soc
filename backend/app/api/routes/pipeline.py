"""Admin demo pipeline orchestration: clean slate reset, batch synthetic eKYC submission,
dynamic N - K bank population, and live status across onboarding, normalization, and replay.
"""

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from procrastinate.exceptions import AlreadyEnqueued
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, text
from sqlmodel import Session, col, select

from app.api.deps import AdminUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.api.routes.captures import StoreDep
from app.api.routes.demo import ingest_liveness_frames
from app.api.routes.replay import ClockPublic, JobState, read_clock_state
from app.bank import alert_states, seen
from app.core.config import settings
from app.core.security import get_password_hash
from app.jobs import (
    CHECKS,
    FINISH_ONBOARDING,
    MONITOR,
    POPULATE_BANK,
    RETENTION_ERASE,
    RETRY_STALLED,
    STALLED_AFTER_S,
    defer_in_session,
    finish_onboarding,
    populate_bank_job,
)
from app.live_review import notify_case
from app.models import (
    BankAccount,
    BankIngestRun,
    BankTransaction,
    Capture,
    CaptureKind,
    IdempotencyRecord,
    OnboardingSession,
    ReviewCase,
    Role,
    User,
    get_datetime_utc,
)
from app.privacy import capture_blob_refs, delete_blobs
from app.stores.audit import SqlAuditLog
from ekyc.capture.card import ingest_card
from ekyc.capture.rejection import CaptureRejected
from ekyc.contracts.capture import CardCapture
from ekyc.contracts.liveness import LivenessCapture
from ekyc.risk.aml.fx import cached_fx
from ekyc.storage.store import ImageStore

router = APIRouter(prefix="/admin/pipeline", tags=["pipeline"])

_JOB_STATES: dict[str, JobState] = {
    "todo": "queued",
    "doing": "running",
    "failed": "failed",
}


class OnboardingPipelineStats(BaseModel):
    total: int
    submitted: int
    approved: int
    in_review: int
    retake: int
    open_cases: int
    decided_cases: int
    cohort_available: int
    checks_jobs_active: int


class BankIngestDayStat(BaseModel):
    day: str
    rows: int
    part: str


class BankIngestPublic(BaseModel):
    run_id: str
    status: str
    stage: str
    source_name: str
    raw_rows: int
    ingested_rows: int
    tail_dropped: int
    total_accounts: int
    onboarded_bound: int
    background_accounts: int
    spare_slots: int
    currencies: int
    fx_version: str
    fx_base: str
    day_stats: list[BankIngestDayStat]
    duration_ms: int | None
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class BankPipelineStats(BaseModel):
    total_accounts: int
    onboarded_accounts: int
    background_accounts: int
    spare_slots: int
    transactions_count: int
    ingest_job: JobState | None
    latest_ingest: BankIngestPublic | None


class FlaggedOnboardedAccount(BaseModel):
    account_id: str
    holder: str
    email: str | None
    status: Literal["active", "locked"]
    max_score: float | None
    open_alerts: int
    case_ids: list[str]


class FxRate(BaseModel):
    currency: str
    units_per_usd: str


class FxSummary(BaseModel):
    version: str
    base: str
    currency_count: int
    rates: list[FxRate]


class PipelineStatus(BaseModel):
    onboarding: OnboardingPipelineStats
    bank: BankPipelineStats
    replay: ClockPublic
    flagged_onboarded: list[FlaggedOnboardedAccount]
    fx: FxSummary


class SeedOnboardingIn(BaseModel):
    count: int | None = Field(default=None, ge=1, le=200)


class SeedOnboardingOut(BaseModel):
    enqueued: int
    case_ids: list[str]
    rejected: list[str]


class PopulateBankIn(BaseModel):
    replace: bool = False


class PopulateBankOut(BaseModel):
    run_id: str
    job_id: int
    status: str


def _cohort_folders() -> list[Path]:
    if not settings.DEMO_SAMPLES_DIR:
        return []
    root = Path(settings.DEMO_SAMPLES_DIR) / "cohort"
    if not root.is_dir():
        return []
    out: list[Path] = []
    for folder in sorted(root.iterdir()):
        if not folder.is_dir():
            continue
        if (
            (folder / "front.jpg").is_file()
            and (folder / "back.jpg").is_file()
            and (folder / "meta.json").is_file()
            and (folder / "face").is_dir()
            and any(p.suffix.lower() == ".jpg" for p in (folder / "face").iterdir())
        ):
            out.append(folder)
    return out


def _has_procrastinate(session: Session) -> bool:
    reg = (
        session.connection()
        .execute(text("SELECT to_regclass('procrastinate_jobs')"))
        .scalar()
    )
    return reg is not None


# A `doing` job whose worker has sent no heartbeat for `STALLED_AFTER_S` belongs to a dead
# worker (`jobs.retry_stalled` puts it back); it is not work in progress.
_STALLED = (
    "status = 'doing' AND (worker_id IS NULL OR worker_id IN ("
    "SELECT id FROM procrastinate_workers WHERE last_heartbeat < "
    "now() - make_interval(secs => :stalled)))"
)
# Queued or running work, without the housekeeping jobs (they never hold a reset back).
_LIVE_WORK = (
    "task_name NOT IN (:retry, :retention) "
    f"AND (status = 'todo' OR (status = 'doing' AND NOT ({_STALLED})))"
)
_LIVE_WORK_PARAMS = {
    "retry": RETRY_STALLED,
    "retention": RETENTION_ERASE,
    "stalled": STALLED_AFTER_S,
}


def _active_checks_jobs(session: Session) -> int:
    if not _has_procrastinate(session):
        return 0
    val = (
        session.connection()
        .execute(
            text(
                "SELECT count(*) FROM procrastinate_jobs "
                f"WHERE task_name = :task AND {_LIVE_WORK}"
            ).bindparams(task=FINISH_ONBOARDING, **_LIVE_WORK_PARAMS)
        )
        .scalar()
    )
    return int(val or 0)


def _ingest_job_state(
    session: Session, latest: BankIngestRun | None
) -> JobState | None:
    if latest is None or not _has_procrastinate(session):
        return None
    status = (
        session.connection()
        .execute(
            text(
                "SELECT status FROM procrastinate_jobs "
                "WHERE task_name = :task AND args->>'run_id' = :run_id "
                "ORDER BY id DESC LIMIT 1"
            ).bindparams(task=POPULATE_BANK, run_id=latest.run_id)
        )
        .scalar()
    )
    return _JOB_STATES.get(str(status)) if status is not None else None


def _to_ingest_public(row: BankIngestRun) -> BankIngestPublic:
    return BankIngestPublic(
        run_id=row.run_id,
        status=row.status,
        stage=row.stage,
        source_name=row.source_name,
        raw_rows=row.raw_rows,
        ingested_rows=row.ingested_rows,
        tail_dropped=row.tail_dropped,
        total_accounts=row.total_accounts,
        onboarded_bound=row.onboarded_bound,
        background_accounts=row.background_accounts,
        spare_slots=row.spare_slots,
        currencies=row.currencies,
        fx_version=row.fx_version,
        fx_base=row.fx_base,
        day_stats=[BankIngestDayStat.model_validate(d) for d in row.day_stats],
        duration_ms=row.duration_ms,
        error=row.error,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def _fx_summary() -> FxSummary:
    fx = cached_fx()
    return FxSummary(
        version="fx_v1",
        base="USD",
        currency_count=len(fx),
        rates=[FxRate(currency=c, units_per_usd=str(r)) for c, r in sorted(fx.items())],
    )


def read_pipeline_status(session: Session) -> PipelineStatus:
    sess_counts = {
        status: int(n)
        for status, n in session.exec(
            select(OnboardingSession.status, func.count()).group_by(
                col(OnboardingSession.status)
            )
        ).all()
    }
    case_counts = {
        status: int(n)
        for status, n in session.exec(
            select(ReviewCase.status, func.count())
            .where(col(ReviewCase.kind) == "onboarding")
            .group_by(col(ReviewCase.status))
        ).all()
    }
    onboarding = OnboardingPipelineStats(
        total=sum(sess_counts.values()),
        submitted=sess_counts.get("submitted", 0),
        approved=sess_counts.get("approved", 0),
        in_review=sess_counts.get("in_review", 0),
        retake=sess_counts.get("retake", 0),
        open_cases=case_counts.get("open", 0) + case_counts.get("in_review", 0),
        decided_cases=case_counts.get("decided", 0),
        cohort_available=len(_cohort_folders()),
        checks_jobs_active=_active_checks_jobs(session),
    )

    onboarded_rows = session.exec(
        select(BankAccount, User)
        .join(User, col(User.id) == col(BankAccount.owner_id))
        .where(col(User.email).not_like("demo______@example.com"))
    ).all()
    background_accounts = int(
        session.exec(
            select(func.count())
            .select_from(BankAccount)
            .join(User, col(User.id) == col(BankAccount.owner_id))
            .where(col(User.email).like("demo______@example.com"))
        ).one()
    )
    spare_slots = int(
        session.exec(
            select(func.count())
            .select_from(BankAccount)
            .where(
                col(BankAccount.owner_id).is_(None),
                col(BankAccount.hold_order).is_not(None),
            )
        ).one()
    )
    transactions_count = int(
        session.exec(select(func.count()).select_from(BankTransaction)).one()
    )
    latest_ingest = session.exec(
        select(BankIngestRun).order_by(col(BankIngestRun.started_at).desc()).limit(1)
    ).first()
    bank = BankPipelineStats(
        total_accounts=len(onboarded_rows) + background_accounts,
        onboarded_accounts=len(onboarded_rows),
        background_accounts=background_accounts,
        spare_slots=spare_slots,
        transactions_count=transactions_count,
        ingest_job=_ingest_job_state(session, latest_ingest),
        latest_ingest=_to_ingest_public(latest_ingest) if latest_ingest else None,
    )

    s = seen(session)
    onboarded_ids = [acc.account_id for acc, _ in onboarded_rows]
    states = alert_states(session, s.run_id, onboarded_ids)
    flagged_onboarded: list[FlaggedOnboardedAccount] = []
    for acc, user in onboarded_rows:
        st = states.get(acc.account_id)
        if st is None:
            continue
        flagged_onboarded.append(
            FlaggedOnboardedAccount(
                account_id=acc.account_id,
                holder=user.full_name or user.email,
                email=user.email,
                status="locked" if st.locked else "active",
                max_score=st.max_score,
                open_alerts=st.open_alerts,
                case_ids=st.case_ids,
            )
        )
    flagged_onboarded.sort(
        key=lambda a: (
            -(a.max_score if a.max_score is not None else -1.0),
            a.account_id,
        )
    )

    return PipelineStatus(
        onboarding=onboarding,
        bank=bank,
        replay=read_clock_state(session),
        flagged_onboarded=flagged_onboarded,
        fx=_fx_summary(),
    )


@router.get("", response_model=PipelineStatus)
def read_pipeline(session: SessionDep, _: AdminUser) -> Any:
    return read_pipeline_status(session)


@router.post("/reset", response_model=PipelineStatus)
def reset_pipeline(
    session: SessionDep, admin: AdminUser, store: StoreDep, key: IdempotencyKey
) -> Any:
    """Reset operational demo tables to a clean slate. Staff accounts, the decisions and
    the audit log are kept (append-only); the reset itself is an audit event. Image-store
    blobs of the deleted captures are removed after the commit."""
    pending_blobs: list[str] = []

    def work() -> PipelineStatus:
        conn = session.connection()
        if _has_procrastinate(session):
            active = conn.execute(
                text(
                    "SELECT count(*) FROM procrastinate_jobs "
                    f"WHERE queue_name IN (:m, :c) AND {_LIVE_WORK}"
                ).bindparams(m=MONITOR, c=CHECKS, **_LIVE_WORK_PARAMS)
            ).scalar()
            if active and int(active) > 0:
                raise HTTPException(status_code=409, detail={"code": "JOB_IN_PROGRESS"})
            # a dead worker's job is closed, so that no worker runs it on the clean slate
            conn.execute(
                text(
                    "SELECT procrastinate_finish_job_v1(id, 'failed', false) "
                    f"FROM procrastinate_jobs WHERE {_STALLED}"
                ).bindparams(stalled=STALLED_AFTER_S)
            )

        capture_ids = session.exec(select(Capture.id)).all()
        pending_blobs.extend(
            ref for cid in capture_ids for ref in capture_blob_refs(store, cid)
        )
        conn.execute(
            text(
                "TRUNCATE TABLE "
                "bank_transaction, bank_account, investigation_note, review_case, "
                "alert, drift_report, business_clock, trace_span, trace, "
                "bank_ingest_run, cardfield, checkrun, faceembedding, "
                "onboarding_session, capture, livenesssession "
                "RESTART IDENTITY"
            )
        )

        for cp_tbl in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
            exists = conn.execute(
                text("SELECT to_regclass(:t)").bindparams(t=cp_tbl)
            ).scalar()
            if exists is not None:
                conn.execute(text(f"TRUNCATE TABLE {cp_tbl} RESTART IDENTITY"))

        session.exec(
            delete(IdempotencyRecord).where(
                col(IdempotencyRecord.owner_id).in_(
                    select(User.id).where(col(User.role) == Role.applicant)
                )
            )
        )
        session.exec(delete(User).where(col(User.role) == Role.applicant))
        SqlAuditLog(session).append(
            actor=f"admin:{admin.id}",
            event_type="pipeline.reset",
            payload={"captures_deleted": len(capture_ids)},
        )
        session.flush()
        return read_pipeline_status(session)

    result = once(
        session,
        owner_id=admin.id,
        scope="pipeline.reset",
        key=key,
        request=request_hash(),
        work=work,
    )
    delete_blobs(store, pending_blobs)
    return result


def _ingest_dossier(
    store: ImageStore, folder: Path
) -> tuple[CardCapture, CardCapture, LivenessCapture]:
    """Store one dossier's card sides and face frames. A rejected image removes what this
    dossier already wrote and re-raises, so the batch goes on without it."""
    done: list[str] = []
    try:
        front = ingest_card(store, (folder / "front.jpg").read_bytes(), "front")
        done.append(front.capture_id)
        back = ingest_card(store, (folder / "back.jpg").read_bytes(), "back")
        done.append(back.capture_id)
        face_paths = sorted(
            p for p in (folder / "face").iterdir() if p.suffix.lower() == ".jpg"
        )
        live = ingest_liveness_frames(store, face_paths)
    except CaptureRejected:
        delete_blobs(store, [r for cid in done for r in capture_blob_refs(store, cid)])
        raise
    return front, back, live


@router.post("/seed-onboarding", response_model=SeedOnboardingOut)
def seed_onboarding(
    body: SeedOnboardingIn,
    session: SessionDep,
    admin: AdminUser,
    store: StoreDep,
    key: IdempotencyKey,
) -> Any:
    """Create applicants from diverse synthetic dossiers and enqueue real onboarding runs."""

    def work() -> SeedOnboardingOut:
        folders = _cohort_folders()
        if not folders:
            raise HTTPException(status_code=409, detail={"code": "COHORT_NOT_FOUND"})
        if body.count is not None:
            folders = folders[: body.count]

        hashed = get_password_hash("pass12345")
        existing_emails = set(session.exec(select(User.email)).all())
        case_ids: list[str] = []
        now = get_datetime_utc()

        rejected: list[str] = []
        for folder in folders:
            try:
                captures = _ingest_dossier(store, folder)
            except CaptureRejected as e:
                rejected.append(f"{folder.name}: {e.code}")
                continue
            front, back, live = captures
            meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
            slug = str(meta.get("email_slug") or folder.name)
            full_name = str(meta.get("full_name") or folder.name)
            email = f"{slug}@example.com"
            if email in existing_emails:
                email = f"{slug}-{uuid.uuid4().hex[:6]}@example.com"
            existing_emails.add(email)

            user = User(
                email=email,
                full_name=full_name,
                hashed_password=hashed,
                is_active=True,
                role=Role.applicant,
                is_superuser=False,
            )
            session.add(user)
            session.flush()

            session.add(
                Capture(
                    id=front.capture_id,
                    owner_id=user.id,
                    kind=CaptureKind.card_front,
                )
            )
            session.add(
                Capture(
                    id=back.capture_id,
                    owner_id=user.id,
                    kind=CaptureKind.card_back,
                )
            )
            session.add(
                Capture(
                    id=live.capture_id,
                    owner_id=user.id,
                    kind=CaptureKind.liveness,
                )
            )

            case_id = f"case-{uuid.uuid4().hex[:16]}"
            session.add(
                OnboardingSession(
                    case_id=case_id,
                    owner_id=user.id,
                    status="submitted",
                    submitted_at=now,
                    front_capture_id=front.capture_id,
                    back_capture_id=back.capture_id,
                    liveness_capture_id=live.capture_id,
                )
            )
            session.flush()
            notify_case(session, case_id)
            defer_in_session(
                session,
                finish_onboarding,
                lock=case_id,
                queueing_lock=case_id,
                case_id=case_id,
            )
            case_ids.append(case_id)

        return SeedOnboardingOut(
            enqueued=len(case_ids), case_ids=case_ids, rejected=rejected
        )

    return once(
        session,
        owner_id=admin.id,
        scope="pipeline.seed_onboarding",
        key=key,
        request=request_hash(str(body.count) if body.count is not None else "all"),
        work=work,
    )


@router.post("/populate-bank", response_model=PopulateBankOut)
def populate_bank(
    body: PopulateBankIn,
    session: SessionDep,
    admin: AdminUser,
    key: IdempotencyKey,
) -> Any:
    """Enqueue dynamic N - K bank population and CSV ingest on `worker-monitor`."""

    def work() -> PopulateBankOut:
        if not body.replace:
            txns_count = int(
                session.exec(select(func.count()).select_from(BankTransaction)).one()
            )
            if txns_count > 0:
                raise HTTPException(
                    status_code=409, detail={"code": "BANK_ALREADY_POPULATED"}
                )

        run = BankIngestRun(
            run_id=f"ingest-{uuid.uuid4().hex[:12]}",
            status="queued",
            stage="queued",
            source_name="HI-Small_Trans.csv",
        )
        session.add(run)
        session.flush()
        try:
            job_id = defer_in_session(
                session,
                populate_bank_job,
                lock="bank.populate",
                queueing_lock="bank.populate",
                run_id=run.run_id,
                replace=body.replace,
            )
        except AlreadyEnqueued:
            raise HTTPException(
                status_code=409, detail={"code": "POPULATE_IN_PROGRESS"}
            ) from None
        return PopulateBankOut(run_id=run.run_id, job_id=job_id, status="queued")

    return once(
        session,
        owner_id=admin.id,
        scope="pipeline.populate_bank",
        key=key,
        request=request_hash(str(body.replace)),
        work=work,
    )
