"""Unit tests for pure helpers in app.api.routes.traces."""

from datetime import UTC, datetime

import pytest

from app.api.routes.traces import (
    TRACE_SORTS,
    USER_SORTS,
    build_facets,
    display_name,
    escape_like,
    latency_shares,
    overview_range,
    parse_sort,
    parse_time_bound,
)


def test_parse_sort_defaults_valid_values_and_rejects_unknown() -> None:
    assert parse_sort(None, None, allowed=TRACE_SORTS, default="started_at") == (
        "started_at",
        "desc",
    )
    assert parse_sort("", "", allowed=USER_SORTS, default="cost_usd") == (
        "cost_usd",
        "desc",
    )
    assert parse_sort("tokens", "asc", allowed=TRACE_SORTS, default="started_at") == (
        "tokens",
        "asc",
    )
    with pytest.raises(ValueError, match="sort"):
        parse_sort("bogus", "desc", allowed=TRACE_SORTS, default="started_at")
    with pytest.raises(ValueError, match="dir"):
        parse_sort("cost_usd", "sideways", allowed=TRACE_SORTS, default="started_at")


def test_build_facets_drops_nulls_and_orders_by_count_desc_then_value() -> None:
    facets = build_facets([(None, 5), ("RED", 2), ("GREEN", 4), ("AMBER", 2)])
    assert [(f.value, f.count) for f in facets] == [
        ("GREEN", 4),
        ("AMBER", 2),
        ("RED", 2),
    ]


def test_parse_time_bound_and_overview_range_default_to_last_seven_days() -> None:
    assert parse_time_bound(None) is None
    assert parse_time_bound("  ") is None
    assert parse_time_bound("2026-11-20") == datetime(2026, 11, 20, 0, 0, tzinfo=UTC)
    assert parse_time_bound("2026-11-20", upper=True) == datetime(
        2026, 11, 20, 23, 59, 59, 999999, tzinfo=UTC
    )
    assert parse_time_bound("2026-11-20T09:30:00+07:00") == datetime(
        2026, 11, 20, 2, 30, tzinfo=UTC
    )
    with pytest.raises(ValueError, match="timestamp"):
        parse_time_bound("not-a-date")

    now = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
    start, end = overview_range(None, None, now=now)
    assert start == datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
    assert end is None

    start2, end2 = overview_range(None, "2026-11-25T12:00:00Z", now=now)
    assert start2 == datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
    assert end2 == now


def test_display_name_latency_shares_and_like_escaping() -> None:
    assert display_name("  An Nguyen ", "an@example.com") == "An Nguyen"
    assert display_name("   ", "an@example.com") == "an@example.com"
    assert display_name(None, "an@example.com") == "an@example.com"
    assert display_name(None, None) is None

    assert latency_shares(200.0, 50.0, 0.0) == (0.0, 0.0)
    assert latency_shares(200.0, 50.0, 1000.0) == (0.2, 0.05)

    assert escape_like(r"a%b_c\d") == r"a\%b\_c\\d"
