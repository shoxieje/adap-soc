"""The chatbot tools' shared frame: the `{status, data, meta}` wrapper, argument checks and
the replay calendar a tool may read."""

from collections.abc import Mapping, Sequence
from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app.chatbot._common import (
    ClockSnapshot,
    DayWindow,
    ToolInputError,
    check_choice,
    parse_iso_date,
    resolve_window,
    to_business_day,
    to_file_day,
)
from ekyc.contracts.chatbot import CALENDAR_MODES, DateRange, ToolMeta, ToolResponse

SOURCE = "postgres:alert"
DAYS = (date(2022, 9, 7), date(2022, 9, 8), date(2022, 9, 9), date(2022, 9, 10))
# a run shown from 2026-11-30: the first replay day is business day 2026-11-30
OFFSET = (date(2026, 11, 30) - DAYS[0]).days


def clock(last_day: date | None, offset_days: int = 0) -> ClockSnapshot:
    return ClockSnapshot(
        run_id="replay-test",
        offset_days=offset_days,
        last_day=last_day,
        replay_days=DAYS,
    )


def window(
    snapshot: ClockSnapshot | None,
    start: object,
    end: object,
    mode: object = "file",
    choices: Mapping[str, tuple[object, Sequence[str]]] | None = None,
) -> DayWindow | ToolResponse:
    return resolve_window(
        snapshot, start, end, calendar_mode=mode, source=SOURCE, choices=choices
    )


def response(result: DayWindow | ToolResponse) -> ToolResponse:
    assert isinstance(result, ToolResponse), result
    return result


def days_of(result: DayWindow | ToolResponse) -> tuple[date, ...]:
    assert isinstance(result, DayWindow), result
    return result.file_days


# ---- the wrapper ----------------------------------------------------------------------


def test_wrapper_dumps_status_data_and_meta_only() -> None:
    r = ToolResponse(status="ok", data={"n": 1}, meta=ToolMeta(source=SOURCE))
    out = r.as_dict()
    assert set(out) == {"status", "data", "meta"}
    # every meta key, null when unset (decision 8 of ekyc.contracts.chatbot)
    assert out["meta"] == dict.fromkeys(ToolMeta.model_fields) | {
        "source": SOURCE,
        "latency_ms": 0,
    }
    assert out["data"] == {"n": 1}


def test_wrapper_dumps_dates_as_iso_strings() -> None:
    meta = ToolMeta(
        source=SOURCE,
        run_id="replay-test",
        calendar_mode="file",
        available_date_range=DateRange(
            start_date=date(2022, 9, 7), end_date=date(2022, 9, 8)
        ),
    )
    out = ToolResponse(status="empty", meta=meta).as_dict()
    assert out["meta"]["available_date_range"] == {
        "start_date": "2022-09-07",
        "end_date": "2022-09-08",
    }
    assert out["data"] == {}


@pytest.mark.parametrize("status", ["ok", "empty", "not_found", "error"])
def test_wrapper_takes_the_contract_statuses(status: str) -> None:
    ToolResponse.model_validate({"status": status, "meta": {"source": SOURCE}})


@pytest.mark.parametrize("status", ["invalid_argument", "out_of_range", "OK", ""])
def test_wrapper_refuses_any_other_status(status: str) -> None:
    with pytest.raises(ValidationError):
        ToolResponse.model_validate({"status": status, "meta": {"source": SOURCE}})


def test_meta_refuses_a_field_the_contract_does_not_have() -> None:
    with pytest.raises(ValidationError):
        ToolMeta.model_validate({"source": SOURCE, "latency_ms": 0, "trace": "x"})


def test_meta_needs_a_source_and_a_non_negative_latency() -> None:
    with pytest.raises(ValidationError):
        ToolMeta.model_validate({"source": ""})
    with pytest.raises(ValidationError):
        ToolMeta.model_validate({"source": SOURCE, "latency_ms": -1})


def test_with_latency_sets_it_and_checks_it() -> None:
    r = ToolResponse(status="ok", meta=ToolMeta(source=SOURCE)).with_latency(12)
    assert r.meta.latency_ms == 12
    with pytest.raises(ValidationError):
        r.with_latency(-5)


# ---- dates ------------------------------------------------------------------------------


def test_parse_iso_date_reads_yyyy_mm_dd() -> None:
    assert parse_iso_date("2022-09-08", name="start_date") == date(2022, 9, 8)


@pytest.mark.parametrize(
    "text",
    [
        "2022/09/08",
        "08-09-2022",
        "2022-9-8",
        "20220908",  # date.fromisoformat takes it; the contract's format does not
        "2022-09-08T00:00",
        "hôm qua",
        "２０２２-０９-０８",  # full-width digits
    ],
)
def test_parse_iso_date_refuses_another_format(text: str) -> None:
    with pytest.raises(ToolInputError, match="YYYY-MM-DD"):
        parse_iso_date(text, name="start_date")


def test_parse_iso_date_refuses_a_day_that_does_not_exist() -> None:
    with pytest.raises(ToolInputError, match="2022-02-30"):
        parse_iso_date("2022-02-30", name="end_date")


@pytest.mark.parametrize("value", ["", "   ", None, 20220908])
def test_parse_iso_date_refuses_an_empty_or_non_text_value(value: object) -> None:
    with pytest.raises(ToolInputError, match="start_date"):
        parse_iso_date(value, name="start_date")


# ---- choices ----------------------------------------------------------------------------


def test_check_choice_passes_a_valid_value() -> None:
    assert check_choice("file", name="calendar_mode", allowed=CALENDAR_MODES) == "file"


@pytest.mark.parametrize("value", ["calendar", "FILE", "", None])
def test_check_choice_refuses_another_value_and_lists_the_valid_ones(
    value: object,
) -> None:
    with pytest.raises(ToolInputError) as err:
        check_choice(value, name="calendar_mode", allowed=CALENDAR_MODES)
    assert err.value.valid_values == ["business", "file"]
    assert err.value.response(SOURCE).as_dict()["data"]["valid_values"] == [
        "business",
        "file",
    ]


def test_calendar_modes_are_the_contracts() -> None:
    assert CALENDAR_MODES == ("business", "file")


# ---- business day <-> file day ----------------------------------------------------------


@pytest.mark.parametrize("offset", [0, OFFSET, -3])
def test_business_and_file_days_convert_both_ways(offset: int) -> None:
    file_day = date(2022, 9, 8)
    business = to_business_day(file_day, offset)
    assert business == file_day + timedelta(days=offset)
    assert to_file_day(business, offset) == file_day


def test_offset_zero_keeps_the_day() -> None:
    assert to_business_day(date(2022, 9, 8), 0) == date(2022, 9, 8)
    assert to_file_day(date(2022, 9, 8), 0) == date(2022, 9, 8)


# ---- the window a tool may read ---------------------------------------------------------


def test_played_days_are_the_replay_days_up_to_the_last_one() -> None:
    assert clock(None).played_days == ()
    assert clock(date(2022, 9, 8)).played_days == DAYS[:2]
    assert clock(date(2022, 9, 10)).played_days == DAYS


def test_bad_date_format_is_an_error_with_a_message() -> None:
    r = response(window(clock(DAYS[-1]), "2022/09/07", "2022-09-08"))
    assert r.status == "error"
    assert "YYYY-MM-DD" in r.data["error"]


@pytest.mark.parametrize("value", ["", None])
def test_empty_date_is_an_error(value: object) -> None:
    r = response(window(clock(DAYS[-1]), "2022-09-07", value))
    assert r.status == "error"
    assert "end_date" in r.data["error"]


def test_start_after_end_is_an_error() -> None:
    r = response(window(clock(DAYS[-1]), "2022-09-10", "2022-09-07"))
    assert r.status == "error"
    assert "start_date" in r.data["error"]


def test_bad_calendar_mode_is_an_error_listing_the_valid_modes() -> None:
    r = response(window(clock(DAYS[-1]), "2022-09-07", "2022-09-08", mode="ngày"))
    assert r.status == "error"
    assert r.data["valid_values"] == ["business", "file"]


def test_choices_are_checked_before_the_dates() -> None:
    choices = {"payment_format": ("INVALID_CHANNEL", ("ACH", "Wire"))}
    r = response(window(clock(DAYS[-1]), "not-a-date", "2022-09-07", choices=choices))
    assert r.status == "error"
    assert "payment_format" in r.data["error"]
    assert r.data["valid_values"] == ["ACH", "Wire"]


def test_choices_are_checked_even_with_no_run() -> None:
    choices = {"group_by": ("week", ("day",))}
    r = response(window(None, "2022-09-07", "2022-09-08", choices=choices))
    assert r.status == "error"


def test_no_current_run_is_empty() -> None:
    r = response(window(None, "2022-09-07", "2022-09-08"))
    assert r.status == "empty"
    assert r.data == {}
    assert r.meta.run_id is None
    assert r.meta.available_date_range is None
    assert r.meta.note


def test_a_run_that_has_played_nothing_is_empty() -> None:
    r = response(window(clock(None), "2022-09-07", "2022-09-10"))
    assert r.status == "empty"
    assert r.meta.run_id == "replay-test"
    assert r.meta.available_date_range is None


def test_days_after_today_are_empty_with_the_available_range() -> None:
    r = response(window(clock(date(2022, 9, 8)), "2022-09-09", "2022-09-10"))
    assert r.status == "empty"
    assert r.meta.available_date_range == DateRange(
        start_date=date(2022, 9, 7), end_date=date(2022, 9, 8)
    )
    assert r.meta.calendar_mode == "file"


def test_days_before_the_replay_are_empty() -> None:
    r = response(window(clock(DAYS[-1]), "2022-09-01", "2022-09-06"))
    assert r.status == "empty"


def test_a_range_over_played_and_unplayed_days_keeps_the_played_ones() -> None:
    w = window(clock(date(2022, 9, 8)), "2022-09-05", "2022-09-10")
    assert days_of(w) == (date(2022, 9, 7), date(2022, 9, 8))


def test_one_played_day() -> None:
    assert days_of(window(clock(DAYS[-1]), "2022-09-09", "2022-09-09")) == (DAYS[2],)


def test_business_mode_reads_business_dates() -> None:
    snap = clock(date(2022, 9, 9), offset_days=OFFSET)
    w = window(snap, "2026-11-30", "2026-12-01", mode="business")
    assert days_of(w) == (date(2022, 9, 7), date(2022, 9, 8))
    assert isinstance(w, DayWindow)
    assert w.meta(SOURCE).available_date_range == DateRange(
        start_date=date(2026, 11, 30), end_date=date(2026, 12, 2)
    )


def test_business_mode_does_not_read_file_dates_when_the_offset_is_not_zero() -> None:
    snap = clock(DAYS[-1], offset_days=OFFSET)
    r = response(window(snap, "2022-09-07", "2022-09-10", mode="business"))
    assert r.status == "empty"
    assert r.meta.available_date_range == DateRange(
        start_date=date(2026, 11, 30), end_date=date(2026, 12, 3)
    )


def test_business_day_after_today_is_empty() -> None:
    snap = clock(date(2022, 9, 8), offset_days=OFFSET)  # today = 2026-12-01
    r = response(window(snap, "2026-12-02", "2026-12-31", mode="business"))
    assert r.status == "empty"


def test_file_mode_ignores_the_offset() -> None:
    snap = clock(DAYS[-1], offset_days=OFFSET)
    assert days_of(window(snap, "2022-09-08", "2022-09-08", mode="file")) == (DAYS[1],)


def test_offset_zero_business_and_file_modes_agree() -> None:
    snap = clock(DAYS[-1], offset_days=0)
    business = days_of(window(snap, "2022-09-07", "2022-09-08", mode="business"))
    assert business == days_of(window(snap, "2022-09-07", "2022-09-08", mode="file"))


def test_window_meta_carries_the_run_and_mode() -> None:
    w = window(
        clock(DAYS[-1], offset_days=OFFSET), "2026-11-30", "2026-11-30", "business"
    )
    assert isinstance(w, DayWindow)
    meta = w.meta(SOURCE, fx_version="fx_v1")
    assert meta.run_id == "replay-test"
    assert meta.calendar_mode == "business"
    assert meta.fx_version == "fx_v1"
    assert w.shown_days == (date(2026, 11, 30),)  # in the asked calendar
    assert w.file_days == (date(2022, 9, 7),)
