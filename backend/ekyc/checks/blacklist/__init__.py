"""Check #8: deterministic screening against a simulated list only."""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date

from ekyc.checks.base import check_result
from ekyc.checks.document.rules import parse_date
from ekyc.contracts.check import CheckInput, CheckResult, CheckStatus
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.timing import Timer


@dataclass(frozen=True)
class BlacklistEntry:
    row_id: str
    full_name: str
    dob: date
    id_number: str | None = None


def _name_key(value: str) -> str:
    folded = unicodedata.normalize("NFD", value.casefold().replace("đ", "d"))
    unaccented = "".join(c for c in folded if not unicodedata.combining(c))
    return " ".join(sorted(unaccented.split()))


def _within_one_typo(left: str, right: str) -> bool:
    if len(left) > len(right):
        left, right = right, left
    if len(right) - len(left) > 1:
        return False
    first = next(
        (
            i
            for i, pair in enumerate(zip(left, right, strict=False))
            if pair[0] != pair[1]
        ),
        len(left),
    )
    if len(left) != len(right):
        return left[first:] == right[first + 1 :]
    return (
        left[first + 1 :] == right[first + 1 :]
        or left[first : first + 2] == right[first : first + 2][::-1]
        and left[first + 2 :] == right[first + 2 :]
    )


@dataclass(frozen=True)
class Blacklist:
    entries: tuple[BlacklistEntry, ...]
    name = "blacklist"
    number = 8

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        timer = Timer()
        name = _name_key(inp.fields.get("full_name", ""))
        dob = parse_date(inp.fields.get("dob", "").strip())
        id_number = "".join(inp.fields.get("id_number", "").split())
        missing = (
            not name or dob is None or re.fullmatch(r"[0-9]{12}", id_number) is None
        )
        candidate = None
        if not missing:
            with timer.stage("match"):
                candidate = next(
                    (
                        row
                        for row in self.entries
                        if row.dob == dob
                        and (row.id_number is None or row.id_number == id_number)
                        and _within_one_typo(_name_key(row.full_name), name)
                    ),
                    None,
                )
        status: CheckStatus = (
            "hard_fail" if candidate else "error" if missing else "pass"
        )
        return check_result(
            self.name,
            cfg,
            timer,
            status=status,
            score=None,
            reasons=["BLACKLIST_MATCH"]
            if candidate
            else ["IDENTITY_FIELDS_UNREADABLE"]
            if missing
            else [],
            evidence={"matched_row_id": candidate.row_id} if candidate else {},
            model_version="blacklist-sim-v1",
        )


# Fabricated demonstration row. A repository or evaluation can inject more simulated rows.
BLACKLIST = Blacklist((BlacklistEntry("sim-001", "Mẫu Thử Nghiệm", date(2000, 1, 1)),))
