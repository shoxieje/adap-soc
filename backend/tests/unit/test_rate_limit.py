from __future__ import annotations

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.core.rate_limit import SIGNUP_IP_LIMIT, AuthRateLimiter, client_ip


class _FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _request(
    *,
    headers: dict[str, str] | None = None,
    client_host: str = "198.51.100.10",
) -> Request:
    raw_headers = [
        (k.lower().encode("latin-1"), v.encode("latin-1"))
        for k, v in (headers or {}).items()
    ]
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/login/access-token",
        "headers": raw_headers,
        "client": (client_host, 12345),
    }
    return Request(scope)


def test_client_ip_uses_cloudflare_header_else_socket() -> None:
    req_cf = _request(
        headers={
            "CF-Connecting-IP": "203.0.113.5",
            "X-Forwarded-For": "198.51.100.2, 10.0.0.1",
        }
    )
    assert client_ip(req_cf) == "203.0.113.5"

    # X-Forwarded-For is client-supplied and never trusted
    req_xff = _request(
        headers={"X-Forwarded-For": "198.51.100.2"}, client_host="192.0.2.9"
    )
    assert client_ip(req_xff) == "192.0.2.9"

    req_sock = _request(client_host="192.0.2.9")
    assert client_ip(req_sock) == "192.0.2.9"


def test_login_locks_email_after_five_failures_and_recovers_after_window() -> None:
    clock = _FakeClock()
    limiter = AuthRateLimiter(clock=clock)

    for _ in range(5):
        limiter.check_login("203.0.113.1", "User@Gmail.com")
        limiter.record_login_failure("203.0.113.1", "user@gmail.com")

    # 6th attempt from the same IP is blocked with HTTP 429 + Retry-After
    with pytest.raises(HTTPException) as exc_info:
        limiter.check_login("203.0.113.1", "USER@gmail.com")
    assert exc_info.value.status_code == 429
    assert exc_info.value.headers is not None
    assert int(exc_info.value.headers["Retry-After"]) >= 1

    # The owner on another IP is not locked out by someone else's failures
    limiter.check_login("203.0.113.99", "user@gmail.com")

    # After 15 minutes the lock expires
    clock.advance(901)
    limiter.check_login("203.0.113.1", "user@gmail.com")


def test_successful_login_clears_email_failure_counter() -> None:
    clock = _FakeClock()
    limiter = AuthRateLimiter(clock=clock)

    for _ in range(4):
        limiter.check_login("203.0.113.1", "victim@gmail.com")
        limiter.record_login_failure("203.0.113.1", "victim@gmail.com")

    limiter.record_login_success("203.0.113.1", "VICTIM@gmail.com")

    # Four more failures should not trigger the 5-failure lockout
    for _ in range(4):
        limiter.check_login("203.0.113.1", "victim@gmail.com")
        limiter.record_login_failure("203.0.113.1", "victim@gmail.com")


def test_login_blocks_credential_stuffing_across_emails_from_one_ip() -> None:
    clock = _FakeClock()
    limiter = AuthRateLimiter(clock=clock)

    for i in range(20):
        email = f"victim{i}@gmail.com"
        limiter.check_login("198.51.100.77", email)
        limiter.record_login_failure("198.51.100.77", email)

    with pytest.raises(HTTPException) as exc_info:
        limiter.check_login("198.51.100.77", "brandnew@gmail.com")
    assert exc_info.value.status_code == 429


def test_password_recovery_limits_per_email_and_per_ip() -> None:
    clock = _FakeClock()
    limiter = AuthRateLimiter(clock=clock)

    for _ in range(3):
        limiter.check_password_recovery("203.0.113.1", "target@gmail.com")

    with pytest.raises(HTTPException) as exc_info:
        limiter.check_password_recovery("203.0.113.2", "TARGET@gmail.com")
    assert exc_info.value.status_code == 429

    # Per-IP limit (10 total across distinct emails)
    for i in range(10):
        limiter.check_password_recovery("198.51.100.5", f"user{i}@gmail.com")

    with pytest.raises(HTTPException) as exc_info:
        limiter.check_password_recovery("198.51.100.5", "user11@gmail.com")
    assert exc_info.value.status_code == 429


def test_reset_password_and_signup_enforce_per_ip_limits() -> None:
    clock = _FakeClock()
    limiter = AuthRateLimiter(clock=clock)

    for _ in range(10):
        limiter.check_reset_password("198.51.100.8")
    with pytest.raises(HTTPException) as exc_info:
        limiter.check_reset_password("198.51.100.8")
    assert exc_info.value.status_code == 429

    for _ in range(SIGNUP_IP_LIMIT):
        limiter.check_signup("198.51.100.9")
    with pytest.raises(HTTPException) as exc_info:
        limiter.check_signup("198.51.100.9")
    assert exc_info.value.status_code == 429


def test_disabled_limiter_allows_unlimited_calls() -> None:
    clock = _FakeClock()
    limiter = AuthRateLimiter(clock=clock, enabled=False)

    for _ in range(30):
        limiter.check_login("198.51.100.1", "a@gmail.com")
        limiter.record_login_failure("198.51.100.1", "a@gmail.com")
        limiter.check_signup("198.51.100.1")
