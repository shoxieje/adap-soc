"""Live review primitives: short HMAC tokens, Postgres LISTEN/NOTIFY hub, and step mapping."""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from typing import Literal

from psycopg import AsyncConnection
from sqlalchemy import text
from sqlmodel import Session

from app.core.config import settings
from app.models import CheckRun, OnboardingSession
from ekyc.storage._kdf import derive_key

log = logging.getLogger(__name__)
CHANNEL, LIVE_TOKEN_SCOPE, LIVE_TOKEN_KDF_LABEL = (
    "review_live",
    "review_live",
    "live-stream",
)
LIVE_TOKEN_TTL_S, PING_INTERVAL_S = 120, 15.0
LiveStep = Literal["card_front", "card_back", "face", "checking", "done"]


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode((s + "=" * (-len(s) % 4)).encode("ascii"))


def _sign(payload_b64: str, secret: str) -> bytes:
    key = derive_key(secret, LIVE_TOKEN_KDF_LABEL)
    return hmac.new(key, payload_b64.encode("ascii"), hashlib.sha256).digest()


def mint_live_token(
    sub: str,
    *,
    secret: str,
    scope: str = LIVE_TOKEN_SCOPE,
    ttl_s: int = LIVE_TOKEN_TTL_S,
    now: float | None = None,
) -> str:
    ts = time.time() if now is None else now
    body = {"sub": sub, "scope": scope, "exp": int(ts) + ttl_s}
    p = _b64e(json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return f"{p}.{_b64e(_sign(p, secret))}"


def verify_live_token(token: str, *, secret: str, now: float | None = None) -> str:
    parts = token.split(".")
    if len(parts) != 2 or not all(parts):
        raise ValueError("malformed token")
    payload_b64, sig_b64 = parts
    try:
        if not hmac.compare_digest(_b64d(sig_b64), _sign(payload_b64, secret)):
            raise ValueError("signature mismatch")
        payload = json.loads(_b64d(payload_b64).decode("utf-8"))
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("invalid token") from exc
    if not isinstance(payload, dict) or payload.get("scope") != LIVE_TOKEN_SCOPE:
        raise ValueError("wrong scope")
    sub, exp = payload.get("sub"), payload.get("exp")
    if (
        not isinstance(sub, str)
        or not sub
        or isinstance(exp, bool)
        or not isinstance(exp, int)
    ):
        raise ValueError("invalid claims")
    if (time.time() if now is None else now) >= exp:
        raise ValueError("token expired")
    return sub


def session_step(s: OnboardingSession) -> LiveStep:
    if s.status in ("approved", "in_review"):
        return "done"
    if s.status == "submitted":
        return "checking"
    if s.status in {"retake", "unsupported", "uncertain"} or s.front_capture_id is None:
        return "card_front"
    if s.back_capture_id is None:
        return "card_back"
    return "face" if s.liveness_capture_id is None else "checking"


def check_duration_ms(run: CheckRun) -> int:
    return sum(run.timings_ms.values()) if run.timings_ms else run.latency_ms


def notify_case(session: Session, case_id: str) -> None:
    """Queue `pg_notify('review_live', case_id)` in the caller's transaction; never fail writes."""
    try:
        with session.begin_nested():
            session.connection().execute(
                text("SELECT pg_notify(:ch, :id)"), {"ch": CHANNEL, "id": case_id}
            )
    except Exception:
        log.warning("pg_notify failed for case_id=%s", case_id, exc_info=True)


def _enqueue(q: asyncio.Queue[str], case_id: str) -> None:
    if q.full():
        with suppress(asyncio.QueueEmpty):
            q.get_nowait()
    with suppress(asyncio.QueueFull):
        q.put_nowait(case_id)


class LiveReviewHub:
    """One async psycopg LISTEN connection per API process, fanned out to per-stream queues."""

    def __init__(self, conninfo: str | None = None) -> None:
        self._conninfo = conninfo
        self._subs: set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[str]]] = set()
        self._task: asyncio.Task[None] | None = None
        self._stop: asyncio.Event | None = None
        self._ready = threading.Event()

    @property
    def subscriber_count(self) -> int:
        return len(self._subs)

    def _dsn(self) -> str:
        if self._conninfo is not None:
            return self._conninfo
        return str(settings.DATABASE_URL).replace(
            "postgresql+psycopg://", "postgresql://", 1
        )

    async def start(self) -> None:
        self._stop = asyncio.Event()
        self._ready.clear()
        self._task = asyncio.create_task(self._listen_loop())

    async def stop(self) -> None:
        if self._stop is not None:
            self._stop.set()
        if self._task is not None:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        self._ready.clear()
        self._subs.clear()

    async def wait_ready(self, timeout: float = 2.0) -> bool:
        return (
            True
            if self._ready.is_set()
            else await asyncio.to_thread(self._ready.wait, timeout)
        )

    @contextmanager
    def subscribe(self) -> Iterator[asyncio.Queue[str]]:
        entry = (asyncio.get_running_loop(), asyncio.Queue[str](maxsize=256))
        self._subs.add(entry)
        try:
            yield entry[1]
        finally:
            self._subs.discard(entry)

    def publish(self, case_id: str) -> None:
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        for loop, q in list(self._subs):
            if loop is running:
                _enqueue(q, case_id)
            elif not loop.is_closed():
                with suppress(RuntimeError):
                    loop.call_soon_threadsafe(_enqueue, q, case_id)

    async def _listen_loop(self) -> None:
        assert self._stop is not None
        while not self._stop.is_set():
            try:
                async with await AsyncConnection.connect(
                    self._dsn(), autocommit=True
                ) as conn:
                    await conn.execute(f"LISTEN {CHANNEL}")
                    self._ready.set()
                    async for n in conn.notifies():
                        if n.payload:
                            self.publish(n.payload)
            except asyncio.CancelledError:
                raise
            except Exception:
                self._ready.clear()
                log.warning(
                    "live-review listener disconnected; retrying", exc_info=True
                )
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=2.0)


live_hub = LiveReviewHub()
