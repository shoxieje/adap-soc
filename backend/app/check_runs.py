"""Recording check runs in the `checkrun` table: the app's `CheckRunRecorder` (`ekyc.service.onboarding`)."""

import hashlib
import json
import uuid
from collections.abc import Callable

from sqlmodel import Session

from app.live_review import notify_case
from app.models import CheckRun
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.fields import keyed_hash

# CommittingCheckRunRecorder's row ids: uuid5 of "<run key>/<check>"
RUN_NAMESPACE = uuid.UUID("6f1c3c2e-6c55-4f0e-9a43-2a9d2b5e7c11")


def _canonical(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False)


def _sha256(obj: object) -> str:
    return hashlib.sha256(_canonical(obj).encode()).hexdigest()


def check_run_row(
    inp: CheckInput,
    cfg: CheckThreshold,
    result: CheckResult,
    *,
    owner_id: uuid.UUID | None,
    source: str,
    trace_id: str,
    key: str,
) -> CheckRun:
    """`key` is IMAGE_STORE_KEY: the input hash is keyed, because the input holds the OCR
    fields and an ID number has few enough unknown digits to guess back from a plain hash."""
    input_hash = keyed_hash(key, "check-input", _canonical(inp.model_dump(mode="json")))
    grey = result.grey_zone
    return CheckRun(
        case_id=inp.subject_id,
        owner_id=owner_id,
        source=source,
        trace_id=trace_id,
        check_name=result.check,
        input_refs=dict(inp.refs),
        input_hash=input_hash,
        status=result.status,
        score=result.score,
        direction=result.direction,
        threshold=result.threshold,
        grey_lo=grey[0] if grey else None,
        grey_hi=grey[1] if grey else None,
        hard_threshold=cfg.hard_threshold,
        reasons=list(result.reasons),
        evidence=dict(result.evidence),
        model_version=result.model_version,
        latency_ms=result.latency_ms,
        timings_ms=dict(result.timings_ms),
        cold_start="model_load" in result.timings_ms,
        # what the audit log chains (M2): the case, the input and the full result
        content_hash=_sha256(
            {
                "case_id": inp.subject_id,
                "input_hash": input_hash,
                "hard_threshold": cfg.hard_threshold,
                "result": result.model_dump(mode="json"),
            }
        ),
    )


class SqlCheckRunRecorder:
    """Adds one row per run to the request's session. Does not commit: the caller's
    transaction (an idempotent write, D-039) commits it with the rest of its work."""

    def __init__(
        self,
        session: Session,
        *,
        owner_id: uuid.UUID | None,
        source: str,
        key: str,
        on_ocr_recorded: Callable[[uuid.UUID], None] | None = None,
    ) -> None:
        self.session, self.owner_id, self.source, self.key = (
            session,
            owner_id,
            source,
            key,
        )
        self.on_ocr_recorded = on_ocr_recorded

    def record(
        self,
        inp: CheckInput,
        cfg: CheckThreshold,
        result: CheckResult,
        *,
        trace_id: str,
    ) -> None:
        row = check_run_row(
            inp,
            cfg,
            result,
            owner_id=self.owner_id,
            source=self.source,
            trace_id=trace_id,
            key=self.key,
        )
        self.session.add(row)
        if result.check == "ocr" and self.on_ocr_recorded is not None:
            self.session.flush()
            self.on_ocr_recorded(row.id)
        notify_case(self.session, inp.subject_id)


def result_from_row(row: CheckRun) -> CheckResult:
    """The `CheckResult` a row was written from (`check_run_row`), validated again."""
    grey = (
        (row.grey_lo, row.grey_hi)
        if row.grey_lo is not None and row.grey_hi is not None
        else None
    )
    return CheckResult.model_validate(
        {
            "check": row.check_name,
            "score": row.score,
            "direction": row.direction,
            "threshold": row.threshold,
            "grey_zone": grey,
            "status": row.status,
            "reasons": row.reasons,
            "evidence": row.evidence,
            "model_version": row.model_version,
            "latency_ms": row.latency_ms,
            "timings_ms": row.timings_ms,
        }
    )


class CommittingCheckRunRecorder:
    """Commits each CheckRun (plus any per-check writes and `pg_notify`) in its own short
    transaction the moment that check returns.

    The row's id is fixed by the run and the check (`run_key`: the case and its card
    retakes), so a retried job that runs a check again finds the committed row, writes
    nothing and hands back its result (`CheckRunRecorder.record`)."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        run_key: str,
        owner_id: uuid.UUID | None,
        source: str,
        key: str,
        on_recorded: Callable[[Session, CheckRun], None] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self.run_key = run_key
        self.owner_id, self.source, self.key = owner_id, source, key
        self.on_recorded = on_recorded

    def record(
        self,
        inp: CheckInput,
        cfg: CheckThreshold,
        result: CheckResult,
        *,
        trace_id: str,
    ) -> CheckResult | None:
        row_id = uuid.uuid5(RUN_NAMESPACE, f"{self.run_key}/{result.check}")
        with self._session_factory() as session:
            committed = session.get(CheckRun, row_id)
            if committed is not None:
                return result_from_row(committed)
            row = check_run_row(
                inp,
                cfg,
                result,
                owner_id=self.owner_id,
                source=self.source,
                trace_id=trace_id,
                key=self.key,
            )
            row.id = row_id
            session.add(row)
            if self.on_recorded is not None:
                session.flush()
                self.on_recorded(session, row)
            notify_case(session, inp.subject_id)
            session.commit()
        return None
