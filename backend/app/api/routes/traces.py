"""Read-only traces and observability metrics API for staff (`ReviewerUser`)."""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import case, func, literal_column, or_
from sqlalchemy import select as sa_select
from sqlmodel import col, select

from app.api.deps import ReviewerUser, SessionDep
from app.models import Trace, TraceSpan, User
from app.traces import EXPLAINER_TRACE, wall_ms

router = APIRouter(tags=["traces"])

SortDir = Literal["asc", "desc"]
TRACE_SORTS = frozenset({"started_at", "duration_ms", "cost_usd", "tokens"})
USER_SORTS = frozenset({"cost_usd", "traces", "last_at"})
# A replay day with a missing model opens one alert per account: cap the tree. The trace's
# `spans` keeps the full count, so the page can say how many were left out.
MAX_DETAIL_SPANS = 2000
MAX_SEARCH_LENGTH = 120


class FacetCount(BaseModel):
    value: str
    count: int


class TraceRow(BaseModel):
    trace_id: str
    name: str
    subject_id: str | None
    user_id: str | None
    user_name: str | None
    started_at: datetime
    duration_ms: float
    llm_ms: float
    tool_ms: float
    outcome: str | None
    spans: int
    tokens_in: int
    tokens_out: int
    cost_usd: float  # priced calls only
    unpriced: int  # LLM calls with tokens but no price: never counted as $0


class TracePage(BaseModel):
    items: list[TraceRow]
    total: int
    facets: dict[str, list[FacetCount]]


class Span(BaseModel):
    id: str
    parent: str | None
    name: str
    kind: str
    start_ms: float
    dur_ms: float
    status: str
    model: str | None
    tokens_in: int
    tokens_out: int
    cost_usd: float | None
    attrs: dict[str, Any]


class AiCall(BaseModel):
    """One LLM call, where it ran and how it went; never the prompt or the answer (S-10)."""

    span_id: str
    trace_id: str
    where: str  # the run it ran in: "onboarding.run", "assistant.chat", ...
    subject_id: str | None  # the case, alert case, conversation or replay day
    user_name: str | None
    at: datetime
    prompt_id: str | None
    model: str | None
    outcome: str  # "ok" | "fallback" | "blocked" | "error"
    tokens_in: int
    tokens_out: int
    cost_usd: float | None
    dur_ms: float


class AiCallPage(BaseModel):
    items: list[AiCall]
    total: int
    facets: dict[str, list[FacetCount]]


class TraceDetail(BaseModel):
    trace: TraceRow
    spans: list[Span]


class TraceUser(BaseModel):
    user_id: str
    user_name: str | None
    first_at: datetime
    last_at: datetime
    traces: int
    tokens: int
    cost_usd: float
    unpriced: int


class TraceUserPage(BaseModel):
    items: list[TraceUser]
    total: int


class OverviewLatency(BaseModel):
    p50_ms: float
    p95_ms: float
    llm_share: float
    tool_share: float


class OverviewDay(BaseModel):
    day: str
    traces: int
    cost_usd: float


class OverviewModel(BaseModel):
    model: str
    calls: int
    tokens: int
    tokens_in: int
    tokens_out: int
    cost_usd: float | None  # null: this model has no price


class OverviewAgent(BaseModel):
    """One prompt's LLM calls: where an agent works and how it fares. `fallback` is a call the
    provider could not answer (the deterministic path took over); `blocked` a call the input
    guard refused before it left; `error` a call that crashed."""

    prompt_id: str
    calls: int
    ok: int
    fallback: int
    blocked: int
    error: int
    tokens_in: int
    tokens_out: int
    cost_usd: float | None  # null: some call ran on a model with no price
    p50_ms: float
    p95_ms: float


class OverviewCheck(BaseModel):
    """One check's runs (the classifiers and rules #1-#10): passed, flagged for review, or
    could not run."""

    check: str
    runs: int
    ok: int
    flag: int
    error: int
    p50_ms: float
    p95_ms: float


class OverviewTool(BaseModel):
    tool: str
    calls: int
    error: int
    p95_ms: float


class OverviewName(BaseModel):
    name: str
    traces: int
    cost_usd: float
    p95_ms: float


class OverviewOutcome(BaseModel):
    outcome: str
    count: int


class OverviewTopUser(BaseModel):
    user_id: str
    user_name: str | None
    cost_usd: float


class Overview(BaseModel):
    traces: int
    spans: int
    tokens: int
    tokens_in: int
    tokens_out: int
    cost_usd: float  # priced calls only
    unpriced: int  # LLM calls with tokens but no price
    latency: OverviewLatency
    by_day: list[OverviewDay]
    by_model: list[OverviewModel]
    agents: list[OverviewAgent]
    checks: list[OverviewCheck]
    tools: list[OverviewTool]
    by_name: list[OverviewName]
    outcomes: list[OverviewOutcome]
    top_users: list[OverviewTopUser]


def parse_sort(
    sort: str | None,
    direction: str | None,
    *,
    allowed: frozenset[str],
    default: str,
) -> tuple[str, SortDir]:
    field = (sort or "").strip() or default
    if field not in allowed:
        raise ValueError(f"Unsupported sort field: {field}")
    raw_dir = (direction or "").strip().lower() or "desc"
    if raw_dir == "asc":
        return field, "asc"
    if raw_dir == "desc":
        return field, "desc"
    raise ValueError(f"Unsupported sort dir: {raw_dir}")


def parse_time_bound(raw: str | None, *, upper: bool = False) -> datetime | None:
    if raw is None or not raw.strip():
        return None
    text = raw.strip()
    if len(text) == 10:
        try:
            d = date.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"Invalid timestamp: {text}") from exc
        if upper:
            return datetime(d.year, d.month, d.day, 23, 59, 59, 999999, tzinfo=UTC)
        return datetime(d.year, d.month, d.day, tzinfo=UTC)
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Invalid timestamp: {text}") from exc
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def overview_range(
    from_raw: str | None,
    to_raw: str | None,
    *,
    now: datetime | None = None,
) -> tuple[datetime, datetime | None]:
    start = parse_time_bound(from_raw)
    end = parse_time_bound(to_raw, upper=True)
    if start is None:
        anchor = end if end is not None else (now or datetime.now(UTC))
        start = anchor - timedelta(days=7)
    return start, end


def build_facets(rows: Sequence[tuple[str | None, int]]) -> list[FacetCount]:
    clean = [(v, int(c)) for v, c in rows if v is not None]
    clean.sort(key=lambda pair: (-pair[1], pair[0]))
    return [FacetCount(value=v, count=c) for v, c in clean]


def display_name(full_name: str | None, email: str | None) -> str | None:
    return (full_name or "").strip() or email


def latency_shares(
    llm_ms: float, tool_ms: float, duration_ms: float
) -> tuple[float, float]:
    if duration_ms <= 0:
        return 0.0, 0.0
    return llm_ms / duration_ms, tool_ms / duration_ms


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _round_cost(value: float | None) -> float | None:
    return None if value is None else round(float(value), 8)


def _sum_cost(col_expr: Any) -> Any:
    return func.coalesce(func.sum(col_expr), 0.0)


def _cost(value: float | None) -> float:
    return round(float(value or 0.0), 8)


def _to_trace_row(row: Trace, full_name: str | None, email: str | None) -> TraceRow:
    return TraceRow(
        trace_id=row.trace_id,
        name=row.name,
        subject_id=row.subject_id,
        user_id=str(row.user_id) if row.user_id is not None else None,
        user_name=display_name(full_name, email),
        started_at=_utc(row.started_at),
        duration_ms=row.duration_ms,
        llm_ms=row.llm_ms,
        tool_ms=row.tool_ms,
        outcome=row.outcome,
        spans=row.spans,
        tokens_in=row.tokens_in,
        tokens_out=row.tokens_out,
        cost_usd=_cost(row.cost_usd),
        unpriced=row.unpriced,
    )


def _to_span(row: TraceSpan) -> Span:
    return Span(
        id=row.id,
        parent=row.parent_id,
        name=row.name,
        kind=row.kind,
        start_ms=row.start_ms,
        dur_ms=row.duration_ms,
        status=row.status,
        model=row.model,
        tokens_in=row.tokens_in,
        tokens_out=row.tokens_out,
        cost_usd=_round_cost(row.cost_usd),
        attrs=dict(row.attrs),
    )


def _order(expr: Any, direction: SortDir) -> Any:
    return expr.asc().nulls_last() if direction == "asc" else expr.desc().nulls_last()


@router.get("/traces", response_model=TracePage)
def list_traces(
    session: SessionDep,
    _: ReviewerUser,
    q: str | None = Query(default=None, max_length=MAX_SEARCH_LENGTH),
    name: Annotated[list[str] | None, Query()] = None,
    outcome: Annotated[list[str] | None, Query()] = None,
    user_id: str | None = None,
    from_: Annotated[str | None, Query(alias="from")] = None,
    to: str | None = None,
    sort: str | None = None,
    dir: str | None = "desc",
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> TracePage:
    try:
        sort_key, sort_dir = parse_sort(
            sort, dir, allowed=TRACE_SORTS, default="started_at"
        )
        start = parse_time_bound(from_)
        end = parse_time_bound(to, upper=True)
        uid = uuid.UUID(user_id.strip()) if user_id and user_id.strip() else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    base: list[Any] = []
    if needle := (q or "").strip():
        esc = escape_like(needle)
        base.append(
            or_(
                col(Trace.trace_id).ilike(f"{esc}%", escape="\\"),
                col(Trace.subject_id).ilike(f"%{esc}%", escape="\\"),
            )
        )
    if uid is not None:
        base.append(col(Trace.user_id) == uid)
    if start is not None:
        base.append(col(Trace.started_at) >= start)
    if end is not None:
        base.append(col(Trace.started_at) <= end)

    names = [v for v in (name or []) if v]
    outcomes = [v for v in (outcome or []) if v]
    by_name = [col(Trace.name).in_(names)] if names else []
    by_outcome = [col(Trace.outcome).in_(outcomes)] if outcomes else []
    all_conds = [*base, *by_name, *by_outcome]

    sort_exprs: dict[str, Any] = {
        "started_at": col(Trace.started_at),
        "duration_ms": col(Trace.duration_ms),
        "cost_usd": col(Trace.cost_usd),
        "tokens": col(Trace.tokens_in) + col(Trace.tokens_out),
    }
    rows = session.exec(
        select(Trace, User.full_name, User.email)
        .outerjoin(User, col(User.id) == col(Trace.user_id))
        .where(*all_conds)
        .order_by(
            _order(sort_exprs[sort_key], sort_dir),
            col(Trace.started_at).desc(),
            col(Trace.trace_id).desc(),
        )
        .offset(offset)
        .limit(limit)
    ).all()
    total = session.exec(
        select(func.count(col(Trace.trace_id))).where(*all_conds)
    ).one()
    name_facet = session.exec(
        select(col(Trace.name), func.count(col(Trace.trace_id)))
        .where(*base, *by_outcome)
        .group_by(col(Trace.name))
    ).all()
    outcome_facet = session.exec(
        select(col(Trace.outcome), func.count(col(Trace.trace_id)))
        .where(*base, *by_name, col(Trace.outcome).is_not(None))
        .group_by(col(Trace.outcome))
    ).all()
    return TracePage(
        items=[_to_trace_row(t, fn, em) for t, fn, em in rows],
        total=int(total),
        facets={
            "name": build_facets(name_facet),
            "outcome": build_facets(outcome_facet),
        },
    )


@router.get("/ai-calls", response_model=AiCallPage)
def list_ai_calls(
    session: SessionDep,
    _: ReviewerUser,
    q: str | None = Query(default=None, max_length=MAX_SEARCH_LENGTH),
    prompt_id: Annotated[list[str] | None, Query()] = None,
    outcome: Annotated[list[str] | None, Query()] = None,
    model: Annotated[list[str] | None, Query()] = None,
    from_: Annotated[str | None, Query(alias="from")] = None,
    to: str | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> AiCallPage:
    """Every LLM call, newest first, filterable by agent (prompt), outcome and model."""
    try:
        start = parse_time_bound(from_)
        end = parse_time_bound(to, upper=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    prompt = col(TraceSpan.attrs)["prompt_id"].astext
    out = case(
        (col(TraceSpan.status) == "error", "error"),
        else_=func.coalesce(col(TraceSpan.attrs)["outcome"].astext, "ok"),
    )
    base: list[Any] = [col(TraceSpan.kind) == "llm"]
    if needle := (q or "").strip():
        esc = escape_like(needle)
        base.append(col(Trace.subject_id).ilike(f"%{esc}%", escape="\\"))
    if start is not None:
        base.append(col(Trace.started_at) >= start)
    if end is not None:
        base.append(col(Trace.started_at) <= end)
    filters = {
        "prompt_id": (prompt, [v for v in (prompt_id or []) if v]),
        "outcome": (out, [v for v in (outcome or []) if v]),
        "model": (col(TraceSpan.model), [v for v in (model or []) if v]),
    }

    def where(skip: str | None = None) -> list[Any]:
        return [
            *base,
            *(e.in_(vals) for k, (e, vals) in filters.items() if vals and k != skip),
        ]

    def joined(*cols: Any) -> Any:
        return (
            sa_select(*cols)
            .select_from(TraceSpan)
            .join(Trace, col(Trace.trace_id) == col(TraceSpan.trace_id))
            .outerjoin(User, col(User.id) == col(Trace.user_id))
        )

    conn = session.connection()
    rows = conn.execute(
        joined(
            col(TraceSpan.id),
            col(Trace.trace_id),
            col(Trace.name),
            col(Trace.subject_id),
            col(User.full_name),
            col(User.email),
            col(Trace.started_at),
            col(TraceSpan.start_ms),
            prompt,
            col(TraceSpan.model),
            out,
            col(TraceSpan.tokens_in),
            col(TraceSpan.tokens_out),
            col(TraceSpan.cost_usd),
            col(TraceSpan.duration_ms),
        )
        .where(*where())
        .order_by(
            col(Trace.started_at).desc(),
            col(TraceSpan.start_ms).desc(),
            col(TraceSpan.id).asc(),
        )
        .offset(offset)
        .limit(limit)
    ).all()
    total = conn.execute(joined(func.count()).where(*where())).scalar_one()
    facets = {
        k: build_facets(
            [
                (v, int(n))
                for v, n in conn.execute(
                    joined(e, func.count())
                    .where(*where(skip=k), e.is_not(None))
                    .group_by(e)
                ).all()
            ]
        )
        for k, (e, _vals) in filters.items()
    }
    return AiCallPage(
        items=[
            AiCall(
                span_id=sid,
                trace_id=tid,
                where=name,
                subject_id=subj,
                user_name=display_name(fn, em),
                at=_utc(started) + timedelta(milliseconds=start_ms),
                prompt_id=pid,
                model=mdl,
                outcome=str(o),
                tokens_in=int(t_in),
                tokens_out=int(t_out),
                cost_usd=_round_cost(cost),
                dur_ms=float(dur),
            )
            for (
                sid,
                tid,
                name,
                subj,
                fn,
                em,
                started,
                start_ms,
                pid,
                mdl,
                o,
                t_in,
                t_out,
                cost,
                dur,
            ) in rows
        ],
        total=int(total),
        facets=facets,
    )


@router.get("/traces/{trace_id}", response_model=TraceDetail)
def get_trace(
    trace_id: str,
    session: SessionDep,
    _: ReviewerUser,
    root: str | None = Query(
        default=None,
        description="Only this span and the spans under it, timed from its start, with "
        "the summary of that subtree (an alert's investigation in its day's trace).",
    ),
) -> TraceDetail:
    row = session.exec(
        select(Trace, User.full_name, User.email)
        .outerjoin(User, col(User.id) == col(Trace.user_id))
        .where(col(Trace.trace_id) == trace_id)
    ).one_or_none()
    if row is None:
        raise HTTPException(
            status_code=404, detail={"code": "TRACE_NOT_FOUND", "trace_id": trace_id}
        )
    trace, full_name, email = row
    spans_q = (
        select(TraceSpan)
        .where(col(TraceSpan.trace_id) == trace_id)
        .order_by(col(TraceSpan.start_ms).asc(), col(TraceSpan.id).asc())
    )
    if root is None:
        spans_q = spans_q.limit(MAX_DETAIL_SPANS)
    spans = session.exec(spans_q).all()
    summary = _to_trace_row(trace, full_name, email)
    if root is not None:
        spans = _subtree(spans, root)
        if not spans:
            raise HTTPException(
                status_code=404,
                detail={"code": "SPAN_NOT_FOUND", "trace_id": trace_id, "span": root},
            )
        summary = _subtree_summary(summary, spans)
        start = spans[0].start_ms
        return TraceDetail(
            trace=summary,
            spans=[
                _to_span(s).model_copy(
                    # the subtree's root is the tree's root: its parent is not in it
                    update={"start_ms": s.start_ms - start}
                    | ({"parent": None} if s.id == root else {})
                )
                for s in spans[:MAX_DETAIL_SPANS]
            ],
        )
    return TraceDetail(trace=summary, spans=[_to_span(s) for s in spans])


def _subtree(spans: Sequence[TraceSpan], root: str) -> list[TraceSpan]:
    """`root` first, then every span under it in the trace's order; empty if it is not
    there."""
    by_id = {s.id: s for s in spans}
    if root not in by_id:
        return []
    children: dict[str, list[str]] = {}
    for s in spans:
        if s.parent_id is not None:
            children.setdefault(s.parent_id, []).append(s.id)
    keep, todo = {root}, [root]
    while todo:
        for child in children.get(todo.pop(), []):
            if child not in keep:  # a corrupt parent cycle ends here
                keep.add(child)
                todo.append(child)
    return [by_id[root], *(s for s in spans if s.id in keep and s.id != root)]


def _subtree_summary(row: TraceRow, spans: list[TraceSpan]) -> TraceRow:
    """The trace's summary counted over `spans` (its root first) only, as
    `app.traces.trace_rows` counts a whole trace."""
    return row.model_copy(
        update={
            "started_at": row.started_at + timedelta(milliseconds=spans[0].start_ms),
            "duration_ms": spans[0].duration_ms,
            "llm_ms": round(wall_ms(spans, {"llm"}), 3),
            "tool_ms": round(wall_ms(spans, {"tool", "check"}), 3),
            "spans": len(spans),
            "tokens_in": sum(s.tokens_in for s in spans),
            "tokens_out": sum(s.tokens_out for s in spans),
            "cost_usd": _cost(
                sum((s.cost_usd for s in spans if s.cost_usd is not None), 0.0)
            ),
            "unpriced": sum(
                1
                for s in spans
                if (s.tokens_in > 0 or s.tokens_out > 0) and s.cost_usd is None
            ),
        }
    )


@router.get("/trace-users", response_model=TraceUserPage)
def list_trace_users(
    session: SessionDep,
    _: ReviewerUser,
    q: str | None = Query(default=None, max_length=MAX_SEARCH_LENGTH),
    sort: str | None = None,
    dir: str | None = "desc",
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
) -> TraceUserPage:
    try:
        sort_key, sort_dir = parse_sort(
            sort, dir, allowed=USER_SORTS, default="cost_usd"
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    conds: list[Any] = [col(Trace.user_id).is_not(None)]
    if needle := (q or "").strip():
        esc = escape_like(needle)
        conds.append(
            or_(
                col(User.full_name).ilike(f"%{esc}%", escape="\\"),
                col(User.email).ilike(f"%{esc}%", escape="\\"),
            )
        )

    traces_col = func.count(col(Trace.trace_id)).label("traces")
    last_at_col = func.max(col(Trace.started_at)).label("last_at")
    cost_col = _sum_cost(col(Trace.cost_usd)).label("total_cost_usd")
    sort_exprs: dict[str, Any] = {
        "cost_usd": cost_col,
        "traces": traces_col,
        "last_at": last_at_col,
    }
    conn = session.connection()
    rows = conn.execute(
        sa_select(
            col(Trace.user_id),
            col(User.full_name),
            col(User.email),
            func.min(col(Trace.started_at)),
            last_at_col,
            traces_col,
            func.coalesce(func.sum(col(Trace.tokens_in) + col(Trace.tokens_out)), 0),
            cost_col,
            func.coalesce(func.sum(col(Trace.unpriced)), 0),
        )
        .join(User, col(User.id) == col(Trace.user_id))
        .where(*conds)
        .group_by(col(Trace.user_id), col(User.full_name), col(User.email))
        .order_by(_order(sort_exprs[sort_key], sort_dir), col(Trace.user_id).asc())
        .offset(offset)
        .limit(limit)
    ).all()
    total = session.exec(
        select(func.count(func.distinct(col(Trace.user_id))))
        .join(User, col(User.id) == col(Trace.user_id))
        .where(*conds)
    ).one()
    return TraceUserPage(
        items=[
            TraceUser(
                user_id=str(uid),
                user_name=display_name(fn, em),
                first_at=_utc(first_at),
                last_at=_utc(last_at),
                traces=int(trace_count),
                tokens=int(tokens),
                cost_usd=_cost(cost),
                unpriced=int(unpriced),
            )
            for uid, fn, em, first_at, last_at, trace_count, tokens, cost, unpriced in rows
        ],
        total=int(total),
    )


def _span_groups(conn: Any, conds: list[Any]) -> dict[str, Any]:
    """The overview's per-agent, per-check and per-tool rows, from the spans of the runs in
    range: an agent is the prompt its LLM calls use, a check and a tool their span attribute."""
    attrs = col(TraceSpan.attrs)
    dur = col(TraceSpan.duration_ms)
    status = col(TraceSpan.status)

    def n_where(cond: Any) -> Any:
        return func.count(col(TraceSpan.id)).filter(cond)

    def pct(q: float) -> Any:
        return func.coalesce(func.percentile_cont(q).within_group(dur), 0.0)

    def grouped(key: Any, kind: str, *cols: Any) -> Sequence[Any]:
        k = key.label("k")
        rows: Sequence[Any] = conn.execute(
            sa_select(k, func.count(col(TraceSpan.id)), *cols)
            .select_from(TraceSpan)
            .join(Trace, col(Trace.trace_id) == col(TraceSpan.trace_id))
            .where(*conds, col(TraceSpan.kind) == kind, key.is_not(None))
            .group_by(literal_column("k"))
            .order_by(func.count(col(TraceSpan.id)).desc(), literal_column("k").asc())
        ).all()
        return rows

    outcome = attrs["outcome"].astext
    priced_all = func.bool_and(col(TraceSpan.cost_usd).is_not(None)).filter(
        col(TraceSpan.tokens_in) + col(TraceSpan.tokens_out) > 0
    )
    agent_rows = grouped(
        attrs["prompt_id"].astext,
        "llm",
        n_where((outcome == "ok") & (status != "error")),
        n_where(outcome == "fallback"),
        n_where(outcome == "blocked"),
        n_where(status == "error"),
        func.coalesce(func.sum(col(TraceSpan.tokens_in)), 0),
        func.coalesce(func.sum(col(TraceSpan.tokens_out)), 0),
        func.sum(col(TraceSpan.cost_usd)),
        priced_all,
        pct(0.5),
        pct(0.95),
    )
    check_rows = grouped(
        attrs["check"].astext,
        "check",
        n_where(status == "ok"),
        n_where(status == "flag"),
        n_where(status == "error"),
        pct(0.5),
        pct(0.95),
    )
    tool_rows = grouped(
        attrs["tool"].astext, "tool", n_where(status == "error"), pct(0.95)
    )
    return {
        "agents": [
            OverviewAgent(
                prompt_id=str(k),
                calls=int(n),
                ok=int(ok),
                fallback=int(fb),
                blocked=int(bl),
                error=int(er),
                tokens_in=int(t_in),
                tokens_out=int(t_out),
                cost_usd=_round_cost(cost) if priced is not False else None,
                p50_ms=float(p50),
                p95_ms=float(p95),
            )
            for k, n, ok, fb, bl, er, t_in, t_out, cost, priced, p50, p95 in agent_rows
        ],
        "checks": [
            OverviewCheck(
                check=str(k),
                runs=int(n),
                ok=int(ok),
                flag=int(fl),
                error=int(er),
                p50_ms=float(p50),
                p95_ms=float(p95),
            )
            for k, n, ok, fl, er, p50, p95 in check_rows
        ],
        "tools": [
            OverviewTool(tool=str(k), calls=int(n), error=int(er), p95_ms=float(p95))
            for k, n, er, p95 in tool_rows
        ],
    }


@router.get("/metrics/overview", response_model=Overview)
def get_overview(
    session: SessionDep,
    _: ReviewerUser,
    from_: Annotated[str | None, Query(alias="from")] = None,
    to: str | None = None,
) -> Overview:
    try:
        start, end = overview_range(from_, to)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    conds: list[Any] = [col(Trace.started_at) >= start]
    if end is not None:
        conds.append(col(Trace.started_at) <= end)

    # runs: every trace but the explainer's follow-up (its cost and spans still count)
    runs = func.count(col(Trace.trace_id)).filter(col(Trace.name) != EXPLAINER_TRACE)
    conn = session.connection()
    (
        traces_n,
        spans_n,
        tokens_in_n,
        tokens_out_n,
        total_cost,
        unpriced_n,
        p50_ms,
        p95_ms,
        sum_dur,
        sum_llm,
        sum_tool,
    ) = conn.execute(
        sa_select(
            runs,
            func.coalesce(func.sum(col(Trace.spans)), 0),
            func.coalesce(func.sum(col(Trace.tokens_in)), 0),
            func.coalesce(func.sum(col(Trace.tokens_out)), 0),
            _sum_cost(col(Trace.cost_usd)),
            func.coalesce(func.sum(col(Trace.unpriced)), 0),
            func.coalesce(
                func.percentile_cont(0.5).within_group(col(Trace.duration_ms)), 0.0
            ),
            func.coalesce(
                func.percentile_cont(0.95).within_group(col(Trace.duration_ms)), 0.0
            ),
            func.coalesce(func.sum(col(Trace.duration_ms)), 0.0),
            func.coalesce(func.sum(col(Trace.llm_ms)), 0.0),
            func.coalesce(func.sum(col(Trace.tool_ms)), 0.0),
        ).where(*conds)
    ).one()
    llm_share, tool_share = latency_shares(
        float(sum_llm), float(sum_tool), float(sum_dur)
    )

    day_expr = func.to_char(
        func.timezone(literal_column("'UTC'"), col(Trace.started_at)),
        literal_column("'YYYY-MM-DD'"),
    ).label("day")
    day_rows = conn.execute(
        sa_select(day_expr, runs, _sum_cost(col(Trace.cost_usd)))
        .where(*conds)
        .group_by(literal_column("day"))
        .order_by(literal_column("day").asc())
    ).all()

    model_cost = func.sum(col(TraceSpan.cost_usd)).label("model_cost_usd")
    model_rows = conn.execute(
        sa_select(
            col(TraceSpan.model),
            func.count(col(TraceSpan.id)),
            func.coalesce(func.sum(col(TraceSpan.tokens_in)), 0),
            func.coalesce(func.sum(col(TraceSpan.tokens_out)), 0),
            model_cost,
        )
        .join(Trace, col(Trace.trace_id) == col(TraceSpan.trace_id))
        .where(*conds, col(TraceSpan.model).is_not(None))
        .group_by(col(TraceSpan.model))
        .order_by(model_cost.desc().nulls_last(), col(TraceSpan.model).asc())
    ).all()

    span_conds = [*conds, col(Trace.trace_id) == col(TraceSpan.trace_id)]
    span_rows = _span_groups(conn, span_conds)

    name_count = func.count(col(Trace.trace_id)).label("traces")
    name_rows = conn.execute(
        sa_select(
            col(Trace.name),
            name_count,
            _sum_cost(col(Trace.cost_usd)),
            func.coalesce(
                func.percentile_cont(0.95).within_group(col(Trace.duration_ms)), 0.0
            ),
        )
        .where(*conds)
        .group_by(col(Trace.name))
        .order_by(name_count.desc(), col(Trace.name).asc())
    ).all()

    outcome_count = func.count(col(Trace.trace_id)).label("cnt")
    outcome_rows = conn.execute(
        sa_select(col(Trace.outcome), outcome_count)
        .where(*conds, col(Trace.outcome).is_not(None))
        .group_by(col(Trace.outcome))
        .order_by(outcome_count.desc(), col(Trace.outcome).asc())
    ).all()

    user_cost = _sum_cost(col(Trace.cost_usd)).label("user_cost_usd")
    user_rows = conn.execute(
        sa_select(col(Trace.user_id), col(User.full_name), col(User.email), user_cost)
        .join(User, col(User.id) == col(Trace.user_id))
        .where(*conds, col(Trace.user_id).is_not(None))
        .group_by(col(Trace.user_id), col(User.full_name), col(User.email))
        .order_by(
            user_cost.desc().nulls_last(),
            func.count(col(Trace.trace_id)).desc(),
            col(Trace.user_id).asc(),
        )
        .limit(10)
    ).all()

    return Overview(
        traces=int(traces_n),
        spans=int(spans_n),
        tokens=int(tokens_in_n) + int(tokens_out_n),
        tokens_in=int(tokens_in_n),
        tokens_out=int(tokens_out_n),
        cost_usd=_cost(total_cost),
        unpriced=int(unpriced_n),
        latency=OverviewLatency(
            p50_ms=float(p50_ms),
            p95_ms=float(p95_ms),
            llm_share=llm_share,
            tool_share=tool_share,
        ),
        by_day=[
            OverviewDay(day=str(day), traces=int(n), cost_usd=_cost(cost))
            for day, n, cost in day_rows
        ],
        by_model=[
            OverviewModel(
                model=str(model),
                calls=int(calls),
                tokens=int(t_in) + int(t_out),
                tokens_in=int(t_in),
                tokens_out=int(t_out),
                cost_usd=_round_cost(cost),
            )
            for model, calls, t_in, t_out, cost in model_rows
        ],
        **span_rows,
        by_name=[
            OverviewName(
                name=str(name),
                traces=int(n),
                cost_usd=_cost(cost),
                p95_ms=float(p95),
            )
            for name, n, cost, p95 in name_rows
        ],
        outcomes=[
            OverviewOutcome(outcome=str(out), count=int(cnt))
            for out, cnt in outcome_rows
        ],
        top_users=[
            OverviewTopUser(
                user_id=str(uid),
                user_name=display_name(fn, em),
                cost_usd=_cost(cost),
            )
            for uid, fn, em, cost in user_rows
        ],
    )
