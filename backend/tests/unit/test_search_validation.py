from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_current_reviewer
from app.api.routes import bank, traces
from app.api.routes.bank import build_account_search_filter
from app.api.routes.traces import MAX_SEARCH_LENGTH, escape_like


def test_escape_like_escapes_wildcards_and_backslash() -> None:
    assert escape_like(r"100%_test\path") == r"100\%\_test\\path"


def test_build_account_search_filter_escapes_wildcards_with_escape_clause() -> None:
    clause, param = build_account_search_filter("  50%_test\\x  ")
    assert "ESCAPE '\\'" in clause
    assert clause.count("ESCAPE '\\'") == 3
    assert param == r"%50\%\_test\\x%"

    empty_clause, empty_param = build_account_search_filter("   ")
    assert empty_clause == ""
    assert empty_param is None


def test_search_routes_reject_overly_long_query_strings() -> None:
    app = FastAPI()
    app.include_router(bank.router)
    app.include_router(traces.router)
    app.dependency_overrides[get_current_reviewer] = lambda: object()

    client = TestClient(app)
    too_long = "a" * (MAX_SEARCH_LENGTH + 1)

    for path in ("/aml/accounts", "/traces", "/ai-calls", "/trace-users"):
        res = client.get(path, params={"q": too_long})
        assert res.status_code == 422, f"Expected 422 for {path}, got {res.status_code}"
