"""Reviewer-only explanation. Render exclusively from checked, deterministic facts."""

import math
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ekyc.agent.guardrails.claims import claims_match
from ekyc.agent.guardrails.numbers import number_matches
from ekyc.agent.llm import LLMClient, LLMInvalidOutput, LLMUnavailable
from ekyc.contracts.check import CheckResult, CheckStatus
from ekyc.observe import observe

_PROMPT_ID = "reviewer_explanation/v1"
_LABELS = {
    "capture_quality": "Độ rõ khung hình",
    "quality_gate": "Chất lượng giấy tờ",
    "document_type": "Loại và mặt giấy tờ",
    "ocr": "Đọc thông tin trên thẻ",
    "cccd_rules": "Kiểm tra thông tin CCCD",
    "forgery": "Kiểm tra giả mạo thẻ",
    "blacklist": "Đối chiếu danh sách đen",
    "face_match": "Đối chiếu khuôn mặt",
    "liveness": "Kiểm tra người thật",
    "deepfake": "Kiểm tra dấu hiệu deepfake",
    "duplicate_face": "Kiểm tra trùng khuôn mặt",
    "attempt_pattern": "Kiểm tra số lần đăng ký",
}
_STATUS: dict[CheckStatus, str] = {
    "pass": "đạt",
    "grey": "chưa đủ chắc chắn",
    "fail": "không đạt",
    "hard_fail": "không đạt, cần thẩm định",
    "error": "chưa có kết quả",
}
_METRIC_LABELS = {"score": "điểm", "threshold": "ngưỡng"}
# The colour as the reviewer sees it, and what it asks of them (architecture §6).
_HEADER = {
    "RED": "Đỏ, cần thẩm định: có bằng chứng gian lận. Xác nhận bằng chứng rồi quyết định.",
    "AMBER": "Vàng, cần thẩm định: chưa đủ chắc chắn, chưa phải bằng chứng gian lận.",
}
# Which side of the threshold is the bad one, from the check's own direction.
_SIDE = {
    "higher_is_riskier": "từ ngưỡng trở lên là đáng ngờ",
    "higher_is_safer": "dưới ngưỡng là chưa đạt",
}


class _NumberQuote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: Literal["score", "threshold"]
    quote: str = Field(min_length=1, max_length=48)


class _Line(BaseModel):
    model_config = ConfigDict(extra="forbid")
    check: str = Field(min_length=1, max_length=32)
    status: CheckStatus
    numbers: list[_NumberQuote] = Field(max_length=2)


class _Explanation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lines: list[_Line] = Field(min_length=1, max_length=10)


def _metrics(result: CheckResult) -> dict[str, float]:
    return {
        name: value
        for name, value in (("score", result.score), ("threshold", result.threshold))
        if value is not None and math.isfinite(value)
    }


def _number(value: float, places: int) -> str:
    """At most `places` decimals, trailing zeros dropped, never scientific notation."""
    text = f"{value:.{places}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _line(result: CheckResult, numbers: dict[str, float]) -> str:
    check = result.check
    text = f"{_LABELS[check]}: {_STATUS[result.status]}."
    if not numbers:
        return text
    # 4 decimals reads well; 6 when 4 would show a score equal to a threshold it is not
    score, threshold = numbers.get("score"), numbers.get("threshold")
    places = (
        6
        if score is not None
        and threshold is not None
        and score != threshold
        and _number(score, 4) == _number(threshold, 4)
        else 4
    )
    pairs = [
        f"{'số phiên' if check == 'attempt_pattern' and k == 'score' else _METRIC_LABELS[k]} {_number(v, places)}"
        for k, v in numbers.items()
    ]
    side = (
        f" ({_SIDE[result.direction]})"
        if "threshold" in numbers and result.direction in _SIDE
        else ""
    )
    return f"{text} {', '.join(pairs).capitalize()}{side}."


def explain_review(
    results: Sequence[CheckResult], outcome: Literal["AMBER", "RED"], llm: LLMClient
) -> str:
    """One retry for blocked content, then the fixed evidence summary."""
    by_check = {r.check: r for r in results if r.check in _LABELS}
    statuses = {name: result.status for name, result in by_check.items()}
    metrics = {name: _metrics(result) for name, result in by_check.items()}
    header = _HEADER[outcome]
    data = {
        "checks": [
            {"check": name, "status": statuses[name], "numbers": metrics[name]}
            for name in sorted(by_check)
        ]
    }
    if by_check:
        with observe("agent.explainer", outcome_input=outcome) as o:
            for _ in range(2):
                try:
                    answer = llm.structured(
                        prompt_id=_PROMPT_ID, data=data, schema=_Explanation
                    )
                except LLMInvalidOutput, ValidationError:
                    continue
                except LLMUnavailable:
                    break
                if not claims_match(
                    [(r.check, r.status) for r in answer.lines], statuses
                ):
                    continue
                if not all(
                    n.field in metrics[r.check]
                    and number_matches(
                        n.quote,
                        metrics[r.check][n.field],
                        ratio=r.check != "attempt_pattern",
                    )
                    for r in answer.lines
                    for n in r.numbers
                ):
                    continue
                o.note(outcome="llm")
                return "\n".join(
                    [
                        f"{header} Do AI viết, không có giá trị quyết định.",
                        *(
                            _line(
                                by_check[r.check],
                                {n.field: metrics[r.check][n.field] for n in r.numbers},
                            )
                            for r in answer.lines
                        ),
                    ]
                )
            o.note(outcome="fallback")
    return "\n".join(
        [
            header,
            *(
                _line(by_check[name], metrics[name])
                for name in sorted(by_check)
                if statuses[name] != "pass"
            ),
        ]
    )
