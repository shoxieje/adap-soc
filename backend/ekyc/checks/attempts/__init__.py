"""Check #10: more than the configured number of sessions under one ID in 24h."""

import re
from collections.abc import Callable
from dataclasses import dataclass

from ekyc.checks.base import check_result
from ekyc.contracts.check import CheckInput, CheckResult, CheckStatus
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.timing import Timer

_ID = re.compile(r"[0-9]{12}")


@dataclass(frozen=True)
class AttemptPattern:
    count_attempts: Callable[[str], int] | None = None
    limit: int = 0
    name = "attempt_pattern"
    number = 10

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        timer = Timer()
        id_number = "".join(inp.fields.get("id_number", "").split())
        count = None
        status: CheckStatus = "error"
        if not _ID.fullmatch(id_number):
            reasons = ["ID_UNREADABLE"]
        elif self.count_attempts is None:
            reasons = ["ATTEMPT_HISTORY_UNAVAILABLE"]
        else:
            with timer.stage("history"):
                count = self.count_attempts(id_number)
            exceeded = count > self.limit
            status = "fail" if exceeded else "pass"
            reasons = ["ID_ATTEMPT_LIMIT_EXCEEDED"] if exceeded else []
        return check_result(
            self.name,
            cfg,
            timer,
            status=status,
            score=float(count) if count is not None else None,
            reasons=reasons,
            evidence={"attempts_24h": count, "limit": self.limit}
            if count is not None
            else {},
            model_version="attempts-v1",
        )


ATTEMPT_PATTERN = AttemptPattern()
