"""Postgres hash-chained audit log store (`SqlAuditLog`).

Serialized via `pg_advisory_xact_lock` within the caller's transaction so rolled-back
transactions leave zero sequence gaps and concurrent writers never fork `prev_hash`.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlmodel import Session, col, select

from app.models import AuditEventRow, AuditPayloadRow, get_datetime_utc
from ekyc.audit.log import (
    GENESIS_HASH,
    compute_event_hash,
    compute_payload_hash,
    normalize_timestamp,
)
from ekyc.contracts.audit import AuditEvent

AUDIT_LOCK_ID = 739104218


class SqlAuditLog:
    def __init__(self, session: Session) -> None:
        self.session = session

    def append(
        self,
        *,
        actor: str,
        event_type: str,
        payload: dict[str, Any],
        trace_id: str | None = None,
        at: datetime | None = None,
        payload_ref: str | None = None,
    ) -> AuditEvent:
        self.session.connection().execute(
            text("SELECT pg_advisory_xact_lock(:lock_id)").bindparams(
                lock_id=AUDIT_LOCK_ID
            )
        )
        last = self.session.exec(
            select(AuditEventRow).order_by(col(AuditEventRow.seq).desc()).limit(1)
        ).first()
        seq = 0 if last is None else last.seq + 1
        prev_hash = GENESIS_HASH if last is None else last.hash

        ts = normalize_timestamp(at or get_datetime_utc())
        ref = payload_ref or f"aud-{uuid.uuid4().hex[:16]}"
        p_hash = compute_payload_hash(payload)
        h = compute_event_hash(
            seq=seq,
            at=ts,
            actor=actor,
            event_type=event_type,
            payload_ref=ref,
            payload_hash=p_hash,
            trace_id=trace_id,
            prev_hash=prev_hash,
        )

        self.session.add(
            AuditPayloadRow(payload_ref=ref, payload=dict(payload), created_at=ts)
        )
        self.session.flush()
        event_row = AuditEventRow(
            seq=seq,
            at=ts,
            actor=actor,
            type=event_type,
            payload_ref=ref,
            payload_hash=p_hash,
            trace_id=trace_id,
            prev_hash=prev_hash,
            hash=h,
        )
        self.session.add(event_row)
        self.session.flush()
        return event_row.to_audit_event()

    def iter_events(self) -> list[AuditEvent]:
        rows = self.session.exec(
            select(AuditEventRow).order_by(col(AuditEventRow.seq))
        ).all()
        return [r.to_audit_event() for r in rows]

    def get_payload(self, payload_ref: str) -> dict[str, Any] | None:
        row = self.session.get(AuditPayloadRow, payload_ref)
        return row.payload if row is not None else None

    def erase_payload(self, payload_ref: str) -> bool:
        row = self.session.get(AuditPayloadRow, payload_ref)
        if row is None or (row.payload is None and row.erased_at is not None):
            return False
        row.payload = None
        row.erased_at = get_datetime_utc()
        self.session.add(row)
        self.session.flush()
        return True
