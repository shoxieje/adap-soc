"""Every route that changes state takes an Idempotency-Key (D-039).

A route added later (the onboarding run, a reviewer decision, an alert action) fails this test
until it declares the key and runs its work through `app.api.idempotency.once()`. Read from the
OpenAPI schema: what the generated client sees is what is checked.
"""

from fastapi import FastAPI

from app.api.idempotency import HEADER
from app.api.main import api_router
from app.core.config import settings

# The API alone, as app.main mounts it: app.main also serves the built frontend, which
# `make check` does not build.
app = FastAPI()
app.include_router(api_router, prefix=settings.API_V1_STR)

WRITES = {"post", "put", "patch", "delete"}

# The template's account routes (sign-in, password reset, user admin, the test-email utility)
# keep the template's behaviour. Listed one by one, not by prefix: a new route under /users
# (erasing an applicant's data, locking an account) must fail this test until it takes the key.
TEMPLATE_WRITES = {
    ("post", "/login/access-token"),
    ("post", "/login/test-token"),
    ("post", "/password-recovery/{email}"),
    ("post", "/password-recovery-html-content/{email}"),
    ("post", "/reset-password/"),
    ("post", "/users/"),
    ("post", "/users/signup"),
    ("patch", "/users/me"),
    ("patch", "/users/me/password"),
    ("delete", "/users/me"),
    ("patch", "/users/{user_id}"),
    ("delete", "/users/{user_id}"),
    ("post", "/utils/test-email/"),
    ("post", "/private/users/"),  # mounted only when FASTAPI_ENV=development
    (
        "post",
        "/review/live/token",
    ),  # stateless 2-minute HMAC stream token; writes no state
}


def _writes() -> list[tuple[str, str, dict[str, object]]]:
    return [
        (method, path, operation)
        for path, operations in app.openapi()["paths"].items()
        for method, operation in operations.items()
        if method in WRITES
    ]


def test_every_write_route_takes_an_idempotency_key() -> None:
    missing = []
    for method, path, operation in _writes():
        if (method, path.removeprefix(settings.API_V1_STR)) in TEMPLATE_WRITES:
            continue
        params = operation.get("parameters", [])
        assert isinstance(params, list)
        if not any(
            p["in"] == "header" and p["name"] == HEADER and p["required"]
            for p in params
        ):
            missing.append(f"{method.upper()} {path}")
    assert not missing, f"write routes without a required {HEADER}: {missing}"


def test_the_guard_sees_the_capture_routes() -> None:
    """The test above must not pass by matching nothing."""
    assert len([p for _, p, _ in _writes() if "/captures/" in p]) == 3
