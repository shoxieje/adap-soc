"""Idempotent writes (D-039): a retried request does its work once.

Every route that changes state takes an `Idempotency-Key` header (one key per user intent,
reused when the client retries) and runs its work through `once()`, which owns the commit:

- first call: claim the key, do the work, store the answer with the work, in one transaction;
- the same key and the same request again: replay the stored answer, do nothing;
- the same key with another request: 422 `IDEMPOTENCY_KEY_REUSED` (a client bug);
- the same key while the first call still runs: wait up to `LOCK_WAIT`, then 409
  `IDEMPOTENCY_IN_PROGRESS`.

A route whose work calls the network (an LLM turn) runs that part before `once()`, with no
lock held (architecture system rule 3), and asks `replayed()` first so a retry of a finished
call does not do it again; `once()` then only records the result.

The key belongs to the signed-in user and a scope (the action), so two applicants or two
actions never share a record. A 4xx answer is stored and replayed like a 200 (it depends only
on the request); an unexpected error rolls everything back, the claim included, so a retry
runs the work again. Files the work wrote to the image store before such an error stay
behind unreferenced (encrypted, harmless).
"""

import hashlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Header, HTTPException
from psycopg.errors import LockNotAvailable
from pydantic import BaseModel
from sqlalchemy import literal_column
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, col, update

from app.models import IdempotencyRecord

HEADER = "Idempotency-Key"
LOCK_WAIT = "2s"

IdempotencyKey = Annotated[
    str,
    Header(
        alias=HEADER,
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_-]+$",
        description="One key per user intent; send the same key when retrying.",
    ),
]


def request_hash(*parts: bytes | str) -> str:
    """sha256 over the parts that make a request (path values, uploaded bytes), each
    length-prefixed so two different splits never hash alike."""
    h = hashlib.sha256()
    for part in parts:
        data = part.encode() if isinstance(part, str) else part
        h.update(len(data).to_bytes(8, "big"))
        h.update(data)
    return h.hexdigest()


def _error(code: str, status_code: int) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code})


def replayed(
    session: Session, *, owner_id: uuid.UUID, scope: str, key: str, request: str
) -> Any:
    """The stored answer of a finished call with this key, as `once()` would replay it, or
    None when there is none yet. For a route whose work is slow and runs before `once()`
    (an LLM turn): a retry answers from the record without doing the work again. Reads
    without a lock and ends the read; `once()` still decides."""
    record = session.get(IdempotencyRecord, (owner_id, scope, key))
    session.rollback()
    if record is None or record.status_code is None:
        return None
    if record.request_hash != request:
        raise _error("IDEMPOTENCY_KEY_REUSED", 422)
    if record.status_code == 200:
        return record.response
    raise HTTPException(status_code=record.status_code, detail=record.response)


def once(
    session: Session,
    *,
    owner_id: uuid.UUID,
    scope: str,
    key: str,
    request: str,
    work: Callable[[], BaseModel],
) -> Any:
    """Run `work` once for (owner, scope, key). `work` must not commit; `request` is
    `request_hash(...)` of everything the work reads from the request."""
    session.connection().exec_driver_sql(f"SET LOCAL lock_timeout = '{LOCK_WAIT}'")
    # One statement claims a new key or locks the existing record: two calls arriving
    # together cannot both see "no record". The no-op update makes RETURNING give the row.
    claim = (
        insert(IdempotencyRecord)
        .values(
            owner_id=owner_id,
            scope=scope,
            key=key,
            request_hash=request,
            created_at=datetime.now(UTC),
        )
        .on_conflict_do_update(
            index_elements=["owner_id", "scope", "key"],
            set_={"scope": scope},
        )
        .returning(
            col(IdempotencyRecord.request_hash),
            col(IdempotencyRecord.status_code),
            col(IdempotencyRecord.response),
            literal_column("xmax = 0"),  # true when this call inserted the row
        )
    )
    try:
        stored_hash, status_code, response, claimed = session.exec(claim).one()
    except OperationalError as e:
        session.rollback()
        if isinstance(e.orig, LockNotAvailable):
            raise _error("IDEMPOTENCY_IN_PROGRESS", 409)
        raise

    if not claimed:
        session.rollback()  # release the record's lock
        if stored_hash != request:
            raise _error("IDEMPOTENCY_KEY_REUSED", 422)
        if status_code == 200:
            return response
        raise HTTPException(status_code=status_code, detail=response)

    def store(status: int, body: Any) -> None:
        session.exec(
            update(IdempotencyRecord)
            .where(
                col(IdempotencyRecord.owner_id) == owner_id,
                col(IdempotencyRecord.scope) == scope,
                col(IdempotencyRecord.key) == key,
            )
            .values(status_code=status, response=body)
        )
        session.commit()

    try:
        result = work()
    except HTTPException as e:
        if e.status_code >= 500:
            session.rollback()
            raise
        store(e.status_code, e.detail)
        raise
    except Exception:
        session.rollback()
        raise
    body = result.model_dump(mode="json")
    store(200, body)
    return body
