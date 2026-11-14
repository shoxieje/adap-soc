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

# The template's account routes: sign-in, password reset, user admin, the demo items and the
# test-email utility. They are not part of the eKYC flow and keep the template's behaviour.
TEMPLATE_PREFIXES = (
    "/login",
    "/password-recovery",
    "/reset-password",
    "/users",
    "/items",
    "/private",
    "/utils",
)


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
        if path.removeprefix(settings.API_V1_STR).startswith(TEMPLATE_PREFIXES):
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
