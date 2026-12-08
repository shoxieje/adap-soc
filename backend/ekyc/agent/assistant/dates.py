"""Resolve explicit replay periods against the replay clock."""

import re
from collections.abc import Mapping
from datetime import date, timedelta
from typing import NamedTuple

from ekyc.agent.guardrails.numbers import date_mentions
from ekyc.agent.guardrails.wording import strip_accents
from ekyc.contracts.chatbot import CalendarMode

_CALENDAR = re.compile(
    r"\b(?:(?P<file>lich file|file calendar|file dates?)|"
    r"(?P<business>lich nghiep vu|business calendar|business dates?))\b"
)
_CONTEXT_DAY = (
    r"(?P<previous>hom truoc|ngay (?:lien )?truoc|previous day|day before)|"
    r"(?P<following>(?:ngay )?hom sau|(?:the )?(?:next|following) day)"
)
CONTEXT_DAY = re.compile(rf"\b(?:{_CONTEXT_DAY})\b")
_RELATIVE = re.compile(
    r"\b(?:(?P<today>hom nay|today)(?:'s)?|(?P<yesterday>hom qua|yesterday)(?:'s)?|"
    r"(?P<week>tuan nay|this week)|(?P<last_week>tuan truoc|last week)|"
    r"(?P<days>(?P<vi>\d+) ngay qua|last (?P<en>\d+) days?)|"
    rf"(?P<whole>toan bo (?:luot )?replay|(?:whole|entire|full) replay)|{_CONTEXT_DAY})\b"
)
_UNRESOLVED = re.compile(
    r"\b(?:hom kia|"
    r"(?:ngay|thang|nam|quy|tuan)\s+(?:\d+|thu\s+\w+|[iv]+|nay|truoc)|"
    r"(?:dau|cuoi|giua)\s+(?:tuan|thang|quy|nam)|"
    r"(?:last|past|this|previous|current|prior)\s+(?:\d+\s+)?(?:days?|weeks?|months?|quarters?|years?|weekends?)|"
    r"(?:start|end|middle) of (?:the )?(?:week|month|quarter|year)|yday|"
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|jun[e]?|jul[y]?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"(?:in|during|since|from|through|until|to|of|last|this) may|mtd|qtd|ytd|"
    r"q[1-4]|(?:19|20|21)\d{2}|\d{1,4}[/\-]\d{1,2}(?:[/\-]\d{1,4})?|\d{1,2}\.\d{1,2}\.\d{4})\b"
)
_RANGE_END = re.compile(r"\s*(?:to|through|until|thru|den|toi|[-–—])\s*")
_BETWEEN = re.compile(r"\b(?:between|giua)\s*$")
_DATE_INTRO = re.compile(r"\bngay\s+$")
_DURATION = re.compile(r"\b(\d+) (?:ngay(?: replay)?|days?)\s+(?=(?:tu|from)\s+$)")
_OPEN_RANGE = re.compile(r"\b(?:since|from|through|until|tu|den|toi)\s*$")


class ReplayPeriod(NamedTuple):
    text: str
    calendar: CalendarMode
    start: date | None = None
    end: date | None = None


def mentions_replay_period(text: str) -> bool:
    """Distinguish an explicit period from the planner's default replay day."""
    return _RELATIVE.search(strip_accents(text).replace("’", "'")) is not None or any(
        day is not None for _, day in date_mentions(text)
    )


def available_replay_dates(
    last_days: Mapping[CalendarMode, date], first_file_day: date | None
) -> dict[CalendarMode, dict[str, str]]:
    if first_file_day is None:
        return {}
    return {
        calendar: {
            "start_date": (first_file_day + (last - last_days["file"])).isoformat(),
            "end_date": last.isoformat(),
        }
        for calendar, last in last_days.items()
    }


def replay_period(
    text: str,
    last_days: Mapping[CalendarMode, date],
    *,
    first_file_day: date | None,
    previous: Mapping[str, str],
) -> ReplayPeriod:
    """Parse one date, one contiguous range, or one replay-relative period."""
    modes = {match.lastgroup for match in _CALENDAR.finditer(text)}
    if len(modes) > 1:
        raise ValueError("mixed calendars")
    text = _CALENDAR.sub(" ", text)
    dates = list(date_mentions(text))
    relatives = list(_RELATIVE.finditer(text))
    if len(relatives) > 1 or len(dates) > 2 or (dates and relatives):
        raise ValueError("multiple periods")

    calendar: CalendarMode = "business"
    relative = relatives[0] if relatives else None
    prior_day = relative is not None and relative.lastgroup in {"previous", "following"}
    if modes:
        calendar = "file" if "file" in modes else "business"
    elif dates and (first := dates[0][1]):
        file_last, business_last = last_days["file"], last_days["business"]
        in_file = first_file_day is not None and first_file_day <= first <= file_last
        in_business = (
            first_file_day is not None
            and first_file_day + (business_last - file_last) <= first <= business_last
        )
        if not in_business and (
            in_file or first.year == file_last.year != business_last.year
        ):
            calendar = "file"
    elif not relative or prior_day:
        calendar = "file" if previous.get("calendar_mode") == "file" else "business"
    anchor = last_days[calendar]
    start = end = None
    if dates:
        first_match, start = dates[0]
        last_match, end = dates[-1]
        if start is None or end is None or start > end:
            raise ValueError("invalid date range")
        if len(dates) == 2:
            separator = text[first_match.end() : last_match.start()]
            between = _BETWEEN.search(text[: first_match.start()])
            if not (
                _RANGE_END.fullmatch(separator)
                or (between and separator.strip() in {"and", "va"})
            ):
                raise ValueError("disjoint dates")
        elif _OPEN_RANGE.search(text[: first_match.start()]) or _BETWEEN.search(
            text[: first_match.start()]
        ):
            raise ValueError("open date range")
        prefix = _DATE_INTRO.sub("", text[: first_match.start()])
        if duration := _DURATION.search(prefix):
            if int(duration[1]) != (end - start).days + 1:
                raise ValueError("duration differs from date range")
            prefix = prefix[: duration.start()] + prefix[duration.end() :]
        text = prefix + " " + text[last_match.end() :]
    elif relative:
        start = end = anchor
        match relative.lastgroup:
            case "yesterday":
                start = end = anchor - timedelta(days=1)
            case "week":
                start = anchor - timedelta(days=anchor.weekday())
            case "last_week":
                start = anchor - timedelta(days=anchor.weekday() + 7)
                end = start + timedelta(days=6)
            case "days":
                count = int(relative["vi"] or relative["en"])
                if not 1 <= count <= anchor.toordinal():
                    raise ValueError("invalid number of days")
                start = anchor - timedelta(days=count - 1)
            case "whole":
                if first_file_day is not None:
                    start = first_file_day + (anchor - last_days["file"])
            case "previous" | "following":
                if (
                    "end_date" not in previous
                    or previous.get("calendar_mode") != calendar
                ):
                    raise ValueError("no previous replay period")
                start = end = date.fromisoformat(previous["end_date"]) + timedelta(
                    days=-1 if relative.lastgroup == "previous" else 1
                )
        prefix = _DATE_INTRO.sub("", text[: relative.start()])
        text = prefix + " " + text[relative.end() :]

    if _UNRESOLVED.search(text):
        raise ValueError("unresolved date expression")
    return ReplayPeriod(text, calendar, start, end)
