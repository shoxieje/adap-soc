import uuid
from collections.abc import Mapping
from typing import Any

import pytest

from app.api.routes.onboarding import _public
from app.models import OnboardingSession
from ekyc.agent.llm import DisabledLLM, T
from ekyc.agent.onboarding.messages import choose_retake_hint


class ScriptedMessageLLM:
    def __init__(self, answer: dict[str, str]) -> None:
        self.answer = answer

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        assert prompt_id == "applicant_message/v1"
        assert data == {
            "template": "retake_card",
            "allowed_hints": ["frame", "lighting"],
        }
        return schema.model_validate(self.answer)


def _session(status: str, hint: str | None) -> OnboardingSession:
    return OnboardingSession(
        case_id="case-synthetic",
        owner_id=uuid.UUID(int=1),
        status=status,
        retake_hint=hint,
    )


def test_retake_message_fills_a_slot_with_reviewable_vietnamese_copy() -> None:
    hint = choose_retake_hint(ScriptedMessageLLM({"hint": "lighting"}))
    assert _public(_session("retake", hint)).message == (
        "Vui lòng chụp lại hai mặt thẻ. Tránh ánh sáng phản chiếu trên thẻ."
    )


@pytest.mark.parametrize(
    "answer", [{"hint": "Hồ sơ bị từ chối"}, {"hint": "lighting", "reason": "risk"}]
)
def test_invalid_hint_uses_the_same_message_as_ai_off(answer: dict[str, str]) -> None:
    hint = choose_retake_hint(ScriptedMessageLLM(answer))
    assert hint == choose_retake_hint(DisabledLLM()) == "frame"
    assert _public(_session("retake", hint)).message == (
        "Vui lòng chụp lại hai mặt thẻ. Giữ thẻ nằm gọn trong khung."
    )


def test_review_message_ignores_internal_or_stale_hints() -> None:
    assert _public(_session("in_review", "BLACKLIST_HIT")).model_dump() == {
        "case_id": "case-synthetic",
        "status": "in_review",
        "message": "Hồ sơ đang được xem xét.",
    }
