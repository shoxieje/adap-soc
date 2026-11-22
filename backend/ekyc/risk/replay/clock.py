"""Which IBM AML days the replay plays, in what order, and what each day is.

The replay plays the validation and test days of the frozen split (7-10 Sep 2022), one per
step: the train days are the model's own data. A day is labelled by its part, never "unseen":
AML-1 chose its early stopping and operating point on the validation days (D-038 (1)).

A run shows the days on a business calendar: `offset_days` is the whole number of days from
the file's date to the date the screens show. A shift by whole days keeps every window and
clock hour, so features and scores do not change (`prepare.shift_to`).
"""

from datetime import date, datetime, timedelta
from typing import Literal

from ekyc.risk.aml.data import load_manifest

DayKind = Literal["validation", "test"]


def _day(text: str) -> date:
    return datetime.fromisoformat(text).date()


_PARTS = load_manifest()["parts"]
_KINDS: dict[str, DayKind] = {"val": "validation", "test": "test"}
REPLAY_DAYS: tuple[date, ...] = tuple(
    _day(_PARTS["val"]["start"]) + timedelta(days=i)
    for i in range((_day(_PARTS["test"]["end"]) - _day(_PARTS["val"]["start"])).days)
)


def day_kind(day: date) -> DayKind:
    for part, kind in _KINDS.items():
        if _day(_PARTS[part]["start"]) <= day < _day(_PARTS[part]["end"]):
            return kind
    raise ValueError(f"{day} is not a replay day")


def next_day(last: date | None) -> date | None:
    """The day after `last` in the replay, the first day if nothing was played, `None` at
    the end."""
    if last is None:
        return REPLAY_DAYS[0]
    i = REPLAY_DAYS.index(last) + 1
    return REPLAY_DAYS[i] if i < len(REPLAY_DAYS) else None


def offset_days(business_start: date) -> int:
    """Whole days from the first replay day to `business_start`, the day the screens show
    for it."""
    return (business_start - REPLAY_DAYS[0]).days
