from datetime import date

import pytest

from ekyc.risk.replay.clock import (
    REPLAY_DAYS,
    day_kind,
    next_day,
    offset_days,
)


def test_the_replay_plays_the_validation_then_the_test_days_of_the_frozen_split() -> (
    None
):
    assert REPLAY_DAYS == tuple(date(2022, 9, d) for d in (7, 8, 9, 10))
    assert [day_kind(d) for d in REPLAY_DAYS] == [
        "validation",
        "validation",
        "test",
        "test",
    ]


def test_a_train_day_is_not_a_replay_day() -> None:
    with pytest.raises(ValueError):
        day_kind(date(2022, 9, 6))


def test_days_come_one_at_a_time_and_end() -> None:
    assert next_day(None) == date(2022, 9, 7)
    assert next_day(date(2022, 9, 8)) == date(2022, 9, 9)
    assert next_day(date(2022, 9, 10)) is None


def test_the_offset_puts_the_first_replay_day_on_the_business_start() -> None:
    assert (
        offset_days(date(2026, 12, 23)) == (date(2026, 12, 23) - date(2022, 9, 7)).days
    )
