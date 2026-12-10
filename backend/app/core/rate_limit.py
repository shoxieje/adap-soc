"""In-memory sliding-window rate limiting and brute-force lockout for auth routes.

Designed for the single-process API behind Cloudflare Tunnel (architecture §8):
uses only stdlib ``deque`` + ``threading.Lock`` with bounded key eviction so
random spoofed keys cannot exhaust memory.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException, Request

LOGIN_IP_FLOOD_LIMIT = 60
LOGIN_IP_FLOOD_WINDOW_S = 300  # 5 minutes

LOGIN_EMAIL_FAIL_LIMIT = 5
LOGIN_IP_FAIL_LIMIT = 20
LOGIN_FAIL_WINDOW_S = 900  # 15 minutes

RECOVERY_EMAIL_LIMIT = 3
RECOVERY_IP_LIMIT = 10
RECOVERY_WINDOW_S = 900  # 15 minutes

RESET_IP_LIMIT = 10
RESET_WINDOW_S = 900  # 15 minutes

SIGNUP_IP_LIMIT = 100  # demo autoplay and a shared venue IP sign up many applicants
SIGNUP_WINDOW_S = 900  # 15 minutes

MAX_TRACKED_KEYS = 10_000


def client_ip(request: Request) -> str:
    """The caller's IP: Cloudflare's header (the deploy reaches the backend only through
    the tunnel, which overwrites it), else the socket peer."""
    cf_ip = request.headers.get("cf-connecting-ip")
    if cf_ip and cf_ip.strip():
        return cf_ip.strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class _SlidingWindowStore:
    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = MAX_TRACKED_KEYS,
    ) -> None:
        self._clock = clock
        self._max_keys = max_keys
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[deque[float], float]] = {}

    def _prune_bucket(self, key: str, now: float, window_s: float) -> deque[float]:
        entry = self._buckets.get(key)
        if entry is None:
            return deque()
        events, _ = entry
        cutoff = now - window_s
        while events and events[0] <= cutoff:
            events.popleft()
        if not events:
            self._buckets.pop(key, None)
        return events

    def _evict_if_needed(self, now: float) -> None:
        if len(self._buckets) < self._max_keys:
            return
        stale = [
            k
            for k, (events, window_s) in self._buckets.items()
            if not events or events[-1] <= now - window_s
        ]
        for k in stale:
            self._buckets.pop(k, None)
        if len(self._buckets) >= self._max_keys:
            # Drop the oldest-activity buckets to keep memory strictly bounded.
            overflow = len(self._buckets) - self._max_keys + 1
            oldest = sorted(
                self._buckets,
                key=lambda k: self._buckets[k][0][-1] if self._buckets[k][0] else 0.0,
            )[:overflow]
            for k in oldest:
                self._buckets.pop(k, None)

    def check(self, key: str, *, limit: int, window_s: float) -> int | None:
        with self._lock:
            now = self._clock()
            events = self._prune_bucket(key, now, window_s)
            if len(events) >= limit:
                retry_after = max(1, math.ceil(events[0] + window_s - now))
                return retry_after
            return None

    def hit(self, key: str, *, limit: int, window_s: float) -> int | None:
        with self._lock:
            now = self._clock()
            events = self._prune_bucket(key, now, window_s)
            if len(events) >= limit:
                retry_after = max(1, math.ceil(events[0] + window_s - now))
                return retry_after
            if key not in self._buckets:
                self._evict_if_needed(now)
            events.append(now)
            self._buckets[key] = (events, window_s)
            return None

    def record(self, key: str, *, window_s: float) -> None:
        with self._lock:
            now = self._clock()
            events = self._prune_bucket(key, now, window_s)
            if key not in self._buckets:
                self._evict_if_needed(now)
            events.append(now)
            self._buckets[key] = (events, window_s)

    def clear(self, key: str) -> None:
        with self._lock:
            self._buckets.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


def _too_many_requests(retry_after: int, message: str) -> HTTPException:
    return HTTPException(
        status_code=429,
        detail=f"{message} Vui lòng thử lại sau {retry_after} giây.",
        headers={"Retry-After": str(retry_after)},
    )


class AuthRateLimiter:
    """Rate limits and brute-force lockout rules for public authentication endpoints."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        enabled: bool | Callable[[], bool] = True,
    ) -> None:
        self._store = _SlidingWindowStore(clock=clock)
        self._enabled = enabled

    def _is_enabled(self) -> bool:
        return self._enabled() if callable(self._enabled) else self._enabled

    def reset(self) -> None:
        self._store.reset()

    def check_login(self, ip: str, email: str) -> None:
        if not self._is_enabled():
            return
        norm_email = email.strip().lower()
        retry = self._store.check(
            f"login:fail:email:{norm_email}:{ip}",
            limit=LOGIN_EMAIL_FAIL_LIMIT,
            window_s=LOGIN_FAIL_WINDOW_S,
        )
        if retry is not None:
            raise _too_many_requests(
                retry, "Tài khoản tạm khoá do nhập sai mật khẩu quá nhiều lần."
            )
        retry = self._store.check(
            f"login:fail:ip:{ip}",
            limit=LOGIN_IP_FAIL_LIMIT,
            window_s=LOGIN_FAIL_WINDOW_S,
        )
        if retry is not None:
            raise _too_many_requests(
                retry, "Quá nhiều lần đăng nhập thất bại từ thiết bị này."
            )
        retry = self._store.hit(
            f"login:req:ip:{ip}",
            limit=LOGIN_IP_FLOOD_LIMIT,
            window_s=LOGIN_IP_FLOOD_WINDOW_S,
        )
        if retry is not None:
            raise _too_many_requests(retry, "Quá nhiều yêu cầu đăng nhập.")

    def record_login_failure(self, ip: str, email: str) -> None:
        if not self._is_enabled():
            return
        norm_email = email.strip().lower()
        self._store.record(
            f"login:fail:email:{norm_email}:{ip}", window_s=LOGIN_FAIL_WINDOW_S
        )
        self._store.record(f"login:fail:ip:{ip}", window_s=LOGIN_FAIL_WINDOW_S)

    def record_login_success(self, ip: str, email: str) -> None:
        norm_email = email.strip().lower()
        self._store.clear(f"login:fail:email:{norm_email}:{ip}")

    def check_password_recovery(self, ip: str, email: str) -> None:
        if not self._is_enabled():
            return
        norm_email = email.strip().lower()
        retry = self._store.check(
            f"recovery:email:{norm_email}",
            limit=RECOVERY_EMAIL_LIMIT,
            window_s=RECOVERY_WINDOW_S,
        )
        if retry is not None:
            raise _too_many_requests(
                retry, "Quá nhiều yêu cầu khôi phục mật khẩu cho email này."
            )
        retry = self._store.hit(
            f"recovery:ip:{ip}",
            limit=RECOVERY_IP_LIMIT,
            window_s=RECOVERY_WINDOW_S,
        )
        if retry is not None:
            raise _too_many_requests(retry, "Quá nhiều yêu cầu khôi phục mật khẩu.")
        self._store.record(f"recovery:email:{norm_email}", window_s=RECOVERY_WINDOW_S)

    def check_reset_password(self, ip: str) -> None:
        if not self._is_enabled():
            return
        retry = self._store.hit(
            f"reset:ip:{ip}",
            limit=RESET_IP_LIMIT,
            window_s=RESET_WINDOW_S,
        )
        if retry is not None:
            raise _too_many_requests(retry, "Quá nhiều yêu cầu đặt lại mật khẩu.")

    def check_signup(self, ip: str) -> None:
        if not self._is_enabled():
            return
        retry = self._store.hit(
            f"signup:ip:{ip}",
            limit=SIGNUP_IP_LIMIT,
            window_s=SIGNUP_WINDOW_S,
        )
        if retry is not None:
            raise _too_many_requests(retry, "Quá nhiều yêu cầu đăng ký tài khoản.")


def _settings_enabled() -> bool:
    from app.core.config import settings

    return settings.AUTH_RATE_LIMIT_ENABLED


auth_limiter = AuthRateLimiter(enabled=_settings_enabled)
