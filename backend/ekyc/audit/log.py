"""Hash-chained append-only audit log and chain verifier (S-11, S-15, E6).

Events carry `payload_ref` and `payload_hash` rather than inline PII or images, so PDPA
erasure can null out a payload row (`erase_payload`) while preserving the cryptographic
hash chain over every event envelope.
"""

import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from ekyc.contracts.audit import AuditEvent

GENESIS_HASH = "0" * 64


def canonical_json(obj: Any) -> str:
    """Deterministic UTF-8 JSON representation (sorted keys, no whitespace, no NaN)."""
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def compute_payload_hash(payload: dict[str, Any]) -> str:
    """SHA-256 hex digest of `canonical_json(payload)`."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def normalize_timestamp(at: datetime) -> datetime:
    """Normalize a timezone-aware timestamp to UTC for lossless DB round-tripping."""
    if at.tzinfo is None:
        raise ValueError("AuditEvent.at must be timezone-aware")
    return at.astimezone(UTC)


def compute_event_hash(
    *,
    seq: int,
    at: datetime,
    actor: str,
    event_type: str,
    payload_ref: str,
    payload_hash: str,
    trace_id: str | None,
    prev_hash: str,
) -> str:
    """Compute the SHA-256 link hash over the canonical event envelope and `prev_hash`."""
    at_iso = normalize_timestamp(at).isoformat(timespec="microseconds")
    envelope = {
        "seq": seq,
        "at": at_iso,
        "actor": actor,
        "type": event_type,
        "payload_ref": payload_ref,
        "payload_hash": payload_hash,
        "trace_id": trace_id,
        "prev_hash": prev_hash,
    }
    return hashlib.sha256(canonical_json(envelope).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ChainBreak:
    """First broken link discovered by `verify_chain`."""

    seq: int
    reason: str


def verify_chain(
    events: Sequence[AuditEvent],
    payloads: Mapping[str, dict[str, Any] | None] | None = None,
) -> ChainBreak | None:
    """Verify hash-chain continuity, per-event hashes, and non-erased payload hashes.

    Returns `None` when the chain is intact (including empty chains and chains with
    PDPA-erased `None` payloads), or the first `ChainBreak`.
    """
    for expected_seq, event in enumerate(events):
        if event.seq != expected_seq:
            return ChainBreak(
                expected_seq, f"expected seq {expected_seq}, got {event.seq}"
            )
        expected_prev = (
            GENESIS_HASH if expected_seq == 0 else events[expected_seq - 1].hash
        )
        if event.prev_hash != expected_prev:
            return ChainBreak(event.seq, "prev_hash mismatch")
        try:
            expected_hash = compute_event_hash(
                seq=event.seq,
                at=event.at,
                actor=event.actor,
                event_type=event.type,
                payload_ref=event.payload_ref,
                payload_hash=event.payload_hash,
                trace_id=event.trace_id,
                prev_hash=event.prev_hash,
            )
        except ValueError as err:
            return ChainBreak(event.seq, f"invalid event timestamp: {err}")
        if event.hash != expected_hash:
            return ChainBreak(event.seq, "event hash mismatch")
        if payloads is not None:
            if event.payload_ref not in payloads:
                return ChainBreak(event.seq, "missing payload row")
            payload = payloads[event.payload_ref]
            if (
                payload is not None
                and compute_payload_hash(payload) != event.payload_hash
            ):
                return ChainBreak(event.seq, "payload_hash mismatch")
    return None


class AuditLog(Protocol):
    def append(
        self,
        *,
        actor: str,
        event_type: str,
        payload: dict[str, Any],
        trace_id: str | None = None,
        at: datetime | None = None,
        payload_ref: str | None = None,
    ) -> AuditEvent: ...

    def iter_events(self) -> list[AuditEvent]: ...

    def get_payload(self, payload_ref: str) -> dict[str, Any] | None: ...

    def erase_payload(self, payload_ref: str) -> bool: ...


class InMemoryAuditLog:
    """In-memory reference implementation of `AuditLog`."""

    def __init__(self) -> None:
        self._events: list[AuditEvent] = []
        self._payloads: dict[str, dict[str, Any] | None] = {}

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
        seq = len(self._events)
        prev_hash = GENESIS_HASH if seq == 0 else self._events[-1].hash
        ts = normalize_timestamp(at or datetime.now(UTC))
        ref = payload_ref or f"aud-{uuid.uuid4().hex[:16]}"
        if ref in self._payloads:
            raise ValueError(f"payload_ref {ref!r} already exists")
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
        event = AuditEvent(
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
        self._payloads[ref] = dict(payload)
        self._events.append(event)
        return event

    def iter_events(self) -> list[AuditEvent]:
        return list(self._events)

    def get_payload(self, payload_ref: str) -> dict[str, Any] | None:
        return self._payloads.get(payload_ref)

    def erase_payload(self, payload_ref: str) -> bool:
        if payload_ref not in self._payloads or self._payloads[payload_ref] is None:
            return False
        self._payloads[payload_ref] = None
        return True
