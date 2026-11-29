"""What every chatbot tool shares: the answer wrapper, the argument checks, the calendar.

**The wrapper** is the chatbot contract's `response_wrapper_schema`
(`chatbot/tools_contract.json:65-144` on `origin/chatbot/phase1-contracts` at a0c7ec3), and
nothing more:

- `status` is `ok | empty | not_found | error` (:75-84);
- `data` is an object (:85-88);
- `meta` needs `source` and `latency_ms >= 0` (:91-103) and may carry `run_id` (:104-110),
  `calendar_mode` (`business | file`, :111-117), `fx_version` (:118-121),
  `available_date_range` (`start_date`, `end_date`, :122-137) and `note` (:138-140).

An error says what was wrong in `data.error`, and a value outside a fixed list also gives
`data.valid_values`, as the contract's mock does (`chatbot/mock_tools.py:1063-1083`). A
`not_found` (a code or term the catalog does not have) has the same shape (`refusal`).

**The calendar.** A replay run shows each file day moved by whole days: business day = file day
+ `business_clock.offset_days` (`app/api/routes/replay.py:67-68`). A tool reads only the replay
days the current run has played, up to `business_clock.last_day`: nothing after "today", and
nothing of an earlier run. A window with no such day is `empty`, with the days there are.

The checks run in a fixed order, so the same bad call always gives the same error: the fixed
choices first (`calendar_mode`, then the tool's own), then the dates, then the calendar.

Everything here is pure except `snapshot_from_session`, the one read of `business_clock`.
"""

import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field
from sqlmodel import Session

from app.replay import current_run
from ekyc.risk.replay.clock import REPLAY_DAYS

Status = Literal["ok", "empty", "not_found", "error"]
CalendarMode = Literal["business", "file"]
CALENDAR_MODES: tuple[CalendarMode, ...] = ("business", "file")

_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")  # ASCII digits only


class DateRange(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start_date: date
    end_date: date


class ToolMeta(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str = Field(min_length=1)  # the table(s) or module the answer was read from
    latency_ms: int = Field(default=0, ge=0)
    run_id: str | None = None
    calendar_mode: CalendarMode | None = None
    fx_version: str | None = None
    available_date_range: DateRange | None = None
    note: str | None = None


class ToolResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Status
    data: dict[str, Any] = Field(default_factory=dict)
    meta: ToolMeta

    def with_latency(self, ms: int) -> Self:
        meta = ToolMeta.model_validate({**self.meta.model_dump(), "latency_ms": ms})
        return self.model_copy(update={"meta": meta})

    def as_dict(self) -> dict[str, Any]:
        """The JSON the LLM layer gets: dates as ISO text, unset `meta` fields left out."""
        return {
            "status": self.status,
            "data": self.model_dump(mode="json", include={"data"})["data"],
            "meta": self.meta.model_dump(mode="json", exclude_none=True),
        }


def elapsed_ms(started: float) -> int:
    """Whole milliseconds since `started`, a `time.perf_counter()` reading."""
    return max(0, round((time.perf_counter() - started) * 1000))


def refusal(
    status: Literal["error", "not_found"],
    message: str,
    *,
    source: str,
    valid_values: Sequence[str] | None = None,
) -> ToolResponse:
    """An answer with no result: `data.error` says why, `data.valid_values` what would do."""
    data: dict[str, Any] = {"error": message}
    if valid_values is not None:
        data["valid_values"] = list(valid_values)
    return ToolResponse(status=status, data=data, meta=ToolMeta(source=source))


class ToolInputError(ValueError):
    """An argument the tool cannot use; `response` turns it into the `error` answer."""

    def __init__(self, message: str, valid_values: Sequence[str] | None = None) -> None:
        super().__init__(message)
        self.valid_values = list(valid_values) if valid_values is not None else None

    def response(self, source: str) -> ToolResponse:
        return refusal(
            "error", str(self), source=source, valid_values=self.valid_values
        )


def parse_iso_date(value: object, *, name: str) -> date:
    """`value` as a date, only in the contract's `YYYY-MM-DD` (`format: date`)."""
    if not isinstance(value, str) or not value.strip():
        raise ToolInputError(f"{name} không được để trống; dùng định dạng YYYY-MM-DD.")
    text = value.strip()
    if not _ISO_DATE.fullmatch(text):
        raise ToolInputError(f"{name} = {value!r} không đúng định dạng YYYY-MM-DD.")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ToolInputError(
            f"{name} = {value!r} không phải một ngày có thật."
        ) from None


def check_choice(value: object, *, name: str, allowed: Sequence[str]) -> str:
    """`value` when it is one of `allowed`, exactly (case counts)."""
    if not isinstance(value, str) or value not in allowed:
        raise ToolInputError(f"{name} không hợp lệ: {value!r}.", valid_values=allowed)
    return value


def to_business_day(file_day: date, offset_days: int) -> date:
    return file_day + timedelta(days=offset_days)


def to_file_day(business_day: date, offset_days: int) -> date:
    return business_day - timedelta(days=offset_days)


@dataclass(frozen=True)
class ClockSnapshot:
    """The current replay run as a tool needs it, read once per call."""

    run_id: str
    offset_days: int
    last_day: date | None  # the file date of the last day played; None before the first
    replay_days: tuple[date, ...]  # the file dates the replay plays, in order

    @property
    def played_days(self) -> tuple[date, ...]:
        """The replay days played so far, file dates, oldest first."""
        last = self.last_day
        return () if last is None else tuple(d for d in self.replay_days if d <= last)

    def shown(self, file_day: date, mode: CalendarMode) -> date:
        return (
            to_business_day(file_day, self.offset_days)
            if mode == "business"
            else file_day
        )

    def available_date_range(self, mode: CalendarMode) -> DateRange | None:
        played = self.played_days
        if not played:
            return None
        return DateRange(
            start_date=self.shown(played[0], mode),
            end_date=self.shown(played[-1], mode),
        )


@dataclass(frozen=True)
class DayWindow:
    """The played days a call asked for: at least one, file dates, oldest first."""

    clock: ClockSnapshot
    calendar_mode: CalendarMode
    file_days: tuple[date, ...]

    @property
    def shown_days(self) -> tuple[date, ...]:
        """The same days in the calendar the call asked in."""
        return tuple(self.clock.shown(d, self.calendar_mode) for d in self.file_days)

    def meta(
        self, source: str, *, fx_version: str | None = None, note: str | None = None
    ) -> ToolMeta:
        return ToolMeta(
            source=source,
            run_id=self.clock.run_id,
            calendar_mode=self.calendar_mode,
            fx_version=fx_version,
            available_date_range=self.clock.available_date_range(self.calendar_mode),
            note=note,
        )


def resolve_window(
    clock: ClockSnapshot | None,
    start_date: object,
    end_date: object,
    *,
    calendar_mode: object,
    source: str,
    choices: Mapping[str, tuple[object, Sequence[str]]] | None = None,
) -> DayWindow | ToolResponse:
    """The played days in `[start_date, end_date]`, or the `error` or `empty` answer.

    `choices` maps each of the tool's fixed-list arguments to `(value, allowed)`; an optional
    argument left unset is not passed. `clock` is None when no run is current.
    """
    try:
        mode: CalendarMode = (
            "business"
            if check_choice(calendar_mode, name="calendar_mode", allowed=CALENDAR_MODES)
            == "business"
            else "file"
        )
        for name, (value, allowed) in (choices or {}).items():
            check_choice(value, name=name, allowed=allowed)
        start = parse_iso_date(start_date, name="start_date")
        end = parse_iso_date(end_date, name="end_date")
        if start > end:
            raise ToolInputError(
                f"start_date ({start.isoformat()}) không được sau end_date ({end.isoformat()})."
            )
    except ToolInputError as bad:
        return bad.response(source)

    if clock is None:
        return ToolResponse(
            status="empty",
            meta=ToolMeta(
                source=source,
                calendar_mode=mode,
                note="Chưa có phiên replay nào đang chạy.",
            ),
        )
    offset = clock.offset_days if mode == "business" else 0
    low, high = to_file_day(start, offset), to_file_day(end, offset)
    found = DayWindow(
        clock=clock,
        calendar_mode=mode,
        file_days=tuple(d for d in clock.played_days if low <= d <= high),
    )
    if not found.file_days:
        return ToolResponse(
            status="empty",
            meta=found.meta(
                source,
                note=(
                    f"Không có ngày replay đã chạy nào từ {start.isoformat()} "
                    f"đến {end.isoformat()} (lịch {mode})."
                ),
            ),
        )
    return found


def snapshot_from_session(session: Session) -> ClockSnapshot | None:
    """The current run's clock (`app.replay.current_run`), or None when no run is current."""
    run = current_run(session)
    if run is None:
        return None
    return ClockSnapshot(
        run_id=run.run_id,
        offset_days=run.offset_days,
        last_day=run.last_day,
        replay_days=REPLAY_DAYS,
    )
