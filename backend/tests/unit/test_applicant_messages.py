import uuid

import pytest

from app.api.routes.onboarding import _public
from app.models import OnboardingSession


def _session(status: str, hint: str | None) -> OnboardingSession:
    return OnboardingSession(
        case_id="case-synthetic",
        owner_id=uuid.UUID(int=1),
        status=status,
        retake_hint=hint,
    )


def test_retake_message_uses_the_deterministic_lighting_hint() -> None:
    assert _public(_session("retake", "lighting")).message == (
        "Vui lòng chụp lại hai mặt thẻ. Tránh ánh sáng phản chiếu trên thẻ."
    )


@pytest.mark.parametrize("hint", ["not-allowed", None, ""])
def test_missing_or_invalid_hint_uses_the_frame_message(hint: str | None) -> None:
    assert _public(_session("retake", hint)).message == (
        "Vui lòng chụp lại hai mặt thẻ. Giữ thẻ nằm gọn trong khung."
    )


def test_review_message_ignores_internal_or_stale_hints() -> None:
    assert _public(_session("in_review", "BLACKLIST_HIT")).model_dump() == {
        "case_id": "case-synthetic",
        "card_retakes": 0,
        "status": "in_review",
        "message": "Hồ sơ đang được xem xét.",
    }
