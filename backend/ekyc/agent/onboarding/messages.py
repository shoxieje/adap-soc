"""Vietnamese applicant copy with closed, prewritten slot values."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from ekyc.agent.llm import LLMClient, LLMUnavailable

_PROMPT_ID = "applicant_message/v1"
_DEFAULT_HINT = "frame"
_RETAKE_HINTS = {
    "frame": "Giữ thẻ nằm gọn trong khung.",
    "lighting": "Tránh ánh sáng phản chiếu trên thẻ.",
}
_STATUS_MESSAGES = {
    "approved": "Đã xác minh.",
    "in_review": "Hồ sơ đang được xem xét.",
}


class RetakeMessageSlots(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hint: Literal["frame", "lighting"]


def choose_retake_hint(llm: LLMClient) -> str:
    """Choose copy after a deterministic retake, using no case data."""
    try:
        return llm.structured(
            prompt_id=_PROMPT_ID,
            data={"template": "retake_card", "allowed_hints": list(_RETAKE_HINTS)},
            schema=RetakeMessageSlots,
        ).hint
    except LLMUnavailable, ValidationError:
        return _DEFAULT_HINT


def applicant_message(status: str, *, retake_hint: str | None) -> str:
    if status == "retake":
        hint = _RETAKE_HINTS.get(retake_hint or "", _RETAKE_HINTS[_DEFAULT_HINT])
        return f"Vui lòng chụp lại hai mặt thẻ. {hint}"
    return _STATUS_MESSAGES.get(status, "Hồ sơ đang được xử lý.")
