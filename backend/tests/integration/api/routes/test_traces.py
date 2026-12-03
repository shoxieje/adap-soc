"""Integration tests for the staff traces and overview metrics API on Postgres."""

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, delete

from app import crud
from app.core.config import settings
from app.models import Trace, TraceSpan, User, UserCreate

API = settings.API_V1_STR
T0 = datetime(2025, 6, 1, 10, 0, 0, tzinfo=UTC)
WIN_FROM = "2025-06-01T00:00:00Z"
WIN_TO = "2025-06-03T23:59:59Z"


@pytest.fixture
def seeded(db: Session) -> Generator[dict[str, str]]:
    tag = uuid.uuid4().hex[:8]
    u1 = crud.create_user(
        session=db,
        user_create=UserCreate(
            email=f"u1-{tag}@example.com",
            password="testpassword123",
            full_name=f"An {tag}",
        ),
    )
    u2 = crud.create_user(
        session=db,
        user_create=UserCreate(
            email=f"u2-{tag}@example.com",
            password="testpassword123",
            full_name=None,
        ),
    )
    t1_id = f"aa{tag}" + "1" * (30 - len(tag))
    t2_id = f"bb{tag}" + "2" * (30 - len(tag))
    t3_id = f"cc{tag}" + "3" * (30 - len(tag))
    traces = [
        Trace(
            trace_id=t1_id,
            name="onboarding.run",
            subject_id=f"case-{tag}-alpha",
            user_id=u1.id,
            started_at=T0,
            duration_ms=1000.0,
            llm_ms=400.0,
            tool_ms=200.0,
            outcome="GREEN",
            spans=2,
            tokens_in=1000,
            tokens_out=200,
            cost_usd=0.00055,
        ),
        Trace(
            trace_id=t2_id,
            name="onboarding.run",
            subject_id=f"case-{tag}-beta",
            user_id=u1.id,
            started_at=T0 + timedelta(hours=2),
            duration_ms=500.0,
            llm_ms=100.0,
            tool_ms=50.0,
            outcome="AMBER",
            spans=2,
            tokens_in=500,
            tokens_out=100,
            cost_usd=0.000275,
        ),
        Trace(
            trace_id=t3_id,
            name="replay.day",
            subject_id=f"day-{tag}-01",
            user_id=u2.id,
            started_at=T0 + timedelta(days=1),
            duration_ms=500.0,
            llm_ms=100.0,
            tool_ms=150.0,
            outcome="RED",
            spans=2,
            tokens_in=200,
            tokens_out=100,
            cost_usd=0.0,
            unpriced=1,
        ),
    ]
    spans = [
        TraceSpan(
            id=f"{tag}s1root",
            trace_id=t1_id,
            parent_id=None,
            name="onboarding.run",
            kind="step",
            start_ms=0.0,
            duration_ms=1000.0,
            status="ok",
            attrs={"case": "alpha"},
        ),
        TraceSpan(
            id=f"{tag}s1llm1",
            trace_id=t1_id,
            parent_id=f"{tag}s1root",
            name="llm.call",
            kind="llm",
            start_ms=25.0,
            duration_ms=400.0,
            status="ok",
            model="gemini-3.1-flash-lite",
            tokens_in=1000,
            tokens_out=200,
            cost_usd=0.00055,
            attrs={"prompt_id": "planner/v1"},
        ),
        TraceSpan(
            id=f"{tag}s2root",
            trace_id=t2_id,
            parent_id=None,
            name="onboarding.run",
            kind="step",
            start_ms=0.0,
            duration_ms=500.0,
            status="flag",
            attrs={},
        ),
        TraceSpan(
            id=f"{tag}s2llm1",
            trace_id=t2_id,
            parent_id=f"{tag}s2root",
            name="llm.call",
            kind="llm",
            start_ms=10.0,
            duration_ms=100.0,
            status="ok",
            model="gemini-3.1-flash-lite",
            tokens_in=500,
            tokens_out=100,
            cost_usd=0.000275,
            attrs={},
        ),
        TraceSpan(
            id=f"{tag}s3root",
            trace_id=t3_id,
            parent_id=None,
            name="replay.day",
            kind="step",
            start_ms=0.0,
            duration_ms=500.0,
            status="ok",
            attrs={},
        ),
        TraceSpan(
            id=f"{tag}s3llm1",
            trace_id=t3_id,
            parent_id=f"{tag}s3root",
            name="llm.call",
            kind="llm",
            start_ms=15.0,
            duration_ms=100.0,
            status="ok",
            model="unpriced-model",
            tokens_in=200,
            tokens_out=100,
            cost_usd=None,
            attrs={},
        ),
    ]
    db.add_all(traces)
    db.flush()
    db.add_all(spans)
    db.commit()
    try:
        yield {
            "tag": tag,
            "u1_id": str(u1.id),
            "u2_id": str(u2.id),
            "u1_name": f"An {tag}",
            "u2_email": f"u2-{tag}@example.com",
            "t1": t1_id,
            "t2": t2_id,
            "t3": t3_id,
        }
    finally:
        db.exec(delete(Trace).where(col(Trace.trace_id).in_([t1_id, t2_id, t3_id])))
        db.exec(delete(User).where(col(User.id).in_([u1.id, u2.id])))
        db.commit()


def test_traces_list_filters_sorts_and_facets(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    seeded: dict[str, str],
) -> None:
    h = superuser_token_headers
    base = {"from": WIN_FROM, "to": WIN_TO}

    # Cost sorts on the priced sum; an unpriced call adds nothing and is counted.
    desc_res = client.get(
        f"{API}/traces", headers=h, params={**base, "sort": "cost_usd", "dir": "desc"}
    )
    assert desc_res.status_code == 200
    body = desc_res.json()
    assert body["total"] == 3
    assert [r["trace_id"] for r in body["items"]] == [
        seeded["t1"],
        seeded["t2"],
        seeded["t3"],
    ]
    first = body["items"][0]
    assert first["user_name"] == seeded["u1_name"]
    assert first["llm_ms"] == pytest.approx(400.0)
    assert first["tool_ms"] == pytest.approx(200.0)
    assert body["items"][2]["user_name"] == seeded["u2_email"]
    assert body["items"][2]["cost_usd"] == 0.0
    assert body["items"][2]["unpriced"] == 1
    assert first["unpriced"] == 0

    asc_res = client.get(
        f"{API}/traces", headers=h, params={**base, "sort": "cost_usd", "dir": "asc"}
    )
    assert [r["trace_id"] for r in asc_res.json()["items"]] == [
        seeded["t3"],
        seeded["t2"],
        seeded["t1"],
    ]

    # Facets apply every filter except their own.
    fac_res = client.get(
        f"{API}/traces",
        headers=h,
        params={**base, "name": ["onboarding.run"], "outcome": ["GREEN"]},
    ).json()
    assert fac_res["total"] == 1
    assert [r["trace_id"] for r in fac_res["items"]] == [seeded["t1"]]
    assert fac_res["facets"]["name"] == [{"value": "onboarding.run", "count": 1}]
    assert fac_res["facets"]["outcome"] == [
        {"value": "AMBER", "count": 1},
        {"value": "GREEN", "count": 1},
    ]
    # Filtering by one name still lists every name, with the other filters applied.
    one_name = client.get(
        f"{API}/traces", headers=h, params={**base, "name": ["replay.day"]}
    ).json()
    assert [r["trace_id"] for r in one_name["items"]] == [seeded["t3"]]
    assert one_name["facets"]["name"] == [
        {"value": "onboarding.run", "count": 2},
        {"value": "replay.day", "count": 1},
    ]

    # q matches trace_id prefix or subject_id substring.
    by_prefix = client.get(
        f"{API}/traces", headers=h, params={**base, "q": f"aa{seeded['tag']}"}
    ).json()
    assert [r["trace_id"] for r in by_prefix["items"]] == [seeded["t1"]]
    by_subj = client.get(
        f"{API}/traces", headers=h, params={**base, "q": f"{seeded['tag']}-beta"}
    ).json()
    assert [r["trace_id"] for r in by_subj["items"]] == [seeded["t2"]]


def test_trace_detail_and_404(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    seeded: dict[str, str],
) -> None:
    h = superuser_token_headers
    r = client.get(f"{API}/traces/{seeded['t1']}", headers=h)
    assert r.status_code == 200
    detail = r.json()
    assert detail["trace"]["trace_id"] == seeded["t1"]
    assert [s["start_ms"] for s in detail["spans"]] == [0.0, 25.0]
    root, llm = detail["spans"]
    assert root["parent"] is None and root["dur_ms"] == pytest.approx(1000.0)
    assert llm["parent"] == root["id"] and llm["dur_ms"] == pytest.approx(400.0)
    assert llm["kind"] == "llm" and llm["model"] == "gemini-3.1-flash-lite"
    assert llm["cost_usd"] == pytest.approx(0.00055)
    assert client.get(f"{API}/traces/does-not-exist", headers=h).status_code == 404


def test_trace_detail_caps_spans_and_preserves_root_lookup(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.api.routes import traces as traces_route

    tag = uuid.uuid4().hex[:8]
    trace_id = f"dd{tag}" + "4" * (30 - len(tag))
    try:
        db.add(
            Trace(
                trace_id=trace_id,
                name="replay.day",
                subject_id=f"day-{tag}",
                started_at=T0,
                duration_ms=500.0,
                spans=5,
            )
        )
        db.flush()
        db.add_all(
            [
                TraceSpan(
                    id=f"{tag}s0",
                    trace_id=trace_id,
                    parent_id=None,
                    name="replay.day",
                    kind="step",
                    start_ms=0.0,
                    duration_ms=500.0,
                    status="ok",
                    attrs={},
                ),
                TraceSpan(
                    id=f"{tag}s1",
                    trace_id=trace_id,
                    parent_id=f"{tag}s0",
                    name="agent.investigator",
                    kind="step",
                    start_ms=10.0,
                    duration_ms=50.0,
                    status="ok",
                    attrs={},
                ),
                TraceSpan(
                    id=f"{tag}s2",
                    trace_id=trace_id,
                    parent_id=f"{tag}s0",
                    name="agent.investigator",
                    kind="step",
                    start_ms=100.0,
                    duration_ms=50.0,
                    status="ok",
                    attrs={},
                ),
                TraceSpan(
                    id=f"{tag}s3",
                    trace_id=trace_id,
                    parent_id=f"{tag}s2",
                    name="llm.call",
                    kind="llm",
                    start_ms=110.0,
                    duration_ms=20.0,
                    status="ok",
                    attrs={},
                ),
                TraceSpan(
                    id=f"{tag}s4",
                    trace_id=trace_id,
                    parent_id=f"{tag}s2",
                    name="tool.call",
                    kind="tool",
                    start_ms=135.0,
                    duration_ms=10.0,
                    status="ok",
                    attrs={},
                ),
            ]
        )
        db.commit()
        monkeypatch.setattr(traces_route, "MAX_DETAIL_SPANS", 2)
        h = superuser_token_headers
        whole = client.get(f"{API}/traces/{trace_id}", headers=h)
        assert whole.status_code == 200
        assert whole.json()["trace"]["spans"] == 5
        assert [s["id"] for s in whole.json()["spans"]] == [f"{tag}s0", f"{tag}s1"]

        sub = client.get(
            f"{API}/traces/{trace_id}", headers=h, params={"root": f"{tag}s2"}
        )
        assert sub.status_code == 200
        assert sub.json()["trace"]["spans"] == 3
        assert [s["id"] for s in sub.json()["spans"]] == [f"{tag}s2", f"{tag}s3"]
    finally:
        db.rollback()
        db.exec(delete(TraceSpan).where(col(TraceSpan.trace_id) == trace_id))
        db.exec(delete(Trace).where(col(Trace.trace_id) == trace_id))
        db.commit()


def test_trace_users_sum_priced_cost_and_count_unpriced(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    seeded: dict[str, str],
) -> None:
    h = superuser_token_headers
    res = client.get(
        f"{API}/trace-users",
        headers=h,
        params={"q": seeded["tag"], "sort": "cost_usd", "dir": "desc"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 2
    u1_row, u2_row = body["items"]
    assert u1_row["user_id"] == seeded["u1_id"]
    assert u1_row["user_name"] == seeded["u1_name"]
    assert u1_row["traces"] == 2 and u1_row["tokens"] == 1800
    assert u1_row["cost_usd"] == pytest.approx(0.000825)
    assert u2_row["user_id"] == seeded["u2_id"]
    assert u2_row["user_name"] == seeded["u2_email"]
    assert u2_row["traces"] == 1 and u2_row["tokens"] == 300
    assert u2_row["cost_usd"] == 0.0 and u2_row["unpriced"] == 1


def test_overview_shares_percentiles_and_unpriced_count(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    seeded: dict[str, str],
) -> None:
    h = superuser_token_headers
    ov = client.get(
        f"{API}/metrics/overview", headers=h, params={"from": WIN_FROM, "to": WIN_TO}
    )
    assert ov.status_code == 200
    data = ov.json()
    assert (data["traces"], data["spans"], data["tokens"]) == (3, 6, 2100)
    # The priced spend stays visible; the unpriced call is counted, not added as $0.
    assert data["cost_usd"] == pytest.approx(0.000825)
    assert data["unpriced"] == 1
    # Shares: sum(llm_ms)=600, sum(tool_ms)=400 over sum(duration_ms)=2000.
    assert data["latency"]["llm_share"] == pytest.approx(0.3)
    assert data["latency"]["tool_share"] == pytest.approx(0.2)
    assert data["latency"]["p50_ms"] == pytest.approx(500.0)
    assert data["latency"]["p95_ms"] == pytest.approx(950.0)
    assert [d["day"] for d in data["by_day"]] == ["2025-06-01", "2025-06-02"]
    assert data["by_day"][0]["cost_usd"] == pytest.approx(0.000825)
    assert data["by_day"][1]["cost_usd"] == 0.0
    models = {m["model"]: m for m in data["by_model"]}
    assert models["gemini-3.1-flash-lite"]["calls"] == 2
    assert models["gemini-3.1-flash-lite"]["cost_usd"] == pytest.approx(0.000825)
    assert models["unpriced-model"]["calls"] == 1
    assert models["unpriced-model"]["cost_usd"] is None
    names = {n["name"]: n for n in data["by_name"]}
    assert names["onboarding.run"]["cost_usd"] == pytest.approx(0.000825)
    assert names["replay.day"]["cost_usd"] == 0.0
    assert [u["user_id"] for u in data["top_users"]] == [
        seeded["u1_id"],
        seeded["u2_id"],
    ]

    empty = client.get(
        f"{API}/metrics/overview",
        headers=h,
        params={"from": "2020-01-01", "to": "2020-01-02"},
    ).json()
    assert empty["traces"] == 0 and empty["cost_usd"] == 0.0
    assert empty["latency"] == {
        "p50_ms": 0.0,
        "p95_ms": 0.0,
        "llm_share": 0.0,
        "tool_share": 0.0,
    }


def test_overview_splits_tokens_and_groups_agents_checks_and_tools(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    seeded: dict[str, str],
    db: Session,
) -> None:
    tag, t1 = seeded["tag"], seeded["t1"]
    root = f"{tag}s1root"

    def span(
        sid: str, name: str, kind: str, dur: float, status: str, **kw: Any
    ) -> TraceSpan:
        return TraceSpan(
            id=f"{tag}{sid}",
            trace_id=t1,
            parent_id=root,
            name=name,
            kind=kind,
            start_ms=50.0,
            duration_ms=dur,
            status=status,
            **kw,
        )

    db.add_all(
        [
            span(
                "fb",
                "llm.call",
                "llm",
                30.0,
                "ok",
                attrs={"prompt_id": "planner/v1", "outcome": "fallback"},
            ),
            span(
                "c1",
                "check.run",
                "check",
                200.0,
                "ok",
                attrs={"check": "ocr", "status": "pass"},
            ),
            span(
                "c2",
                "check.run",
                "check",
                400.0,
                "flag",
                attrs={"check": "ocr", "status": "review"},
            ),
            span(
                "c3",
                "check.run",
                "check",
                100.0,
                "error",
                attrs={"check": "liveness", "status": "error"},
            ),
            span("t1", "tool.call", "tool", 20.0, "ok", attrs={"tool": "window"}),
            span("t2", "tool.call", "tool", 40.0, "error", attrs={"tool": "window"}),
        ]
    )
    db.commit()

    data = client.get(
        f"{API}/metrics/overview",
        headers=superuser_token_headers,
        params={"from": WIN_FROM, "to": WIN_TO},
    ).json()
    assert (data["tokens_in"], data["tokens_out"]) == (1700, 400)
    models = {m["model"]: m for m in data["by_model"]}
    assert models["gemini-3.1-flash-lite"]["tokens_in"] == 1500
    assert models["gemini-3.1-flash-lite"]["tokens_out"] == 300

    agents = {a["prompt_id"]: a for a in data["agents"]}
    planner = agents["planner/v1"]
    # The seeded call carries no outcome attribute; only a noted "ok" counts as ok.
    assert (planner["calls"], planner["ok"], planner["fallback"]) == (2, 0, 1)
    assert (planner["tokens_in"], planner["tokens_out"]) == (1000, 200)
    assert planner["cost_usd"] == pytest.approx(0.00055)

    checks = {c["check"]: c for c in data["checks"]}
    assert (checks["ocr"]["runs"], checks["ocr"]["ok"], checks["ocr"]["flag"]) == (
        2,
        1,
        1,
    )
    assert checks["ocr"]["p95_ms"] == pytest.approx(390.0)
    assert (checks["liveness"]["runs"], checks["liveness"]["error"]) == (1, 1)

    assert data["tools"] == [
        {"tool": "window", "calls": 2, "error": 1, "p95_ms": pytest.approx(39.0)}
    ]


def test_ai_calls_lists_llm_calls_with_where_and_facets(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    seeded: dict[str, str],
) -> None:
    h = superuser_token_headers
    base = {"from": WIN_FROM, "to": WIN_TO}
    page = client.get(f"{API}/ai-calls", headers=h, params=base).json()
    assert page["total"] == 3
    # Newest run first; each call names the run it ran in and its subject.
    first = page["items"][0]
    assert (first["trace_id"], first["where"], first["model"]) == (
        seeded["t3"],
        "replay.day",
        "unpriced-model",
    )
    assert first["outcome"] == "ok" and first["cost_usd"] is None
    assert first["user_name"] == seeded["u2_email"]
    facet = {f["value"]: f["count"] for f in page["facets"]["model"]}
    assert facet == {"gemini-3.1-flash-lite": 2, "unpriced-model": 1}

    planner = client.get(
        f"{API}/ai-calls", headers=h, params={**base, "prompt_id": "planner/v1"}
    ).json()
    assert [i["trace_id"] for i in planner["items"]] == [seeded["t1"]]
    assert planner["items"][0]["subject_id"] == f"case-{seeded['tag']}-alpha"


def test_non_reviewer_is_forbidden_on_all_trace_endpoints(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
) -> None:
    h = normal_user_token_headers
    for path in (
        f"{API}/traces",
        f"{API}/traces/any-id",
        f"{API}/trace-users",
        f"{API}/metrics/overview",
        f"{API}/ai-calls",
    ):
        assert client.get(path, headers=h).status_code == 403
