import pytest
from pydantic import ValidationError

from ekyc.contracts.liveness import LivenessCapture
from ekyc.contracts.planner import PlannerAction


@pytest.mark.parametrize("action", ["approve", "reject", "lock"])
def test_planner_has_no_decision_actions(action: str) -> None:
    """S-2: no planner output outside the PlannerAction schema."""
    with pytest.raises(ValidationError):
        PlannerAction.model_validate(
            {"action": action, "target": "case", "user_message_key": "x"}
        )


def test_planner_action_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        PlannerAction.model_validate(
            {
                "action": "finish",
                "target": "policy",
                "user_message_key": "x",
                "outcome": "GREEN",
            }
        )


def _capture(t_ms: list[int]) -> dict[str, object]:
    return {
        "capture_id": "cap-1",
        "session_nonce": "nonce-1",
        "challenge": ["turn_left", "turn_right"],
        "still": "img-still",
        "frames": [{"t_ms": t, "image": f"img-{i}"} for i, t in enumerate(t_ms)],
        "decode_fps": 10,
        "duration_ms": 1000,
        "width": 640,
        "height": 480,
    }


def test_liveness_capture_frames_must_be_in_time_order() -> None:
    """#6 reads the challenge from the frame order (D-035)."""
    LivenessCapture.model_validate(_capture([0, 100, 200]))
    with pytest.raises(ValidationError):
        LivenessCapture.model_validate(_capture([0, 200, 100]))
    with pytest.raises(ValidationError):
        LivenessCapture.model_validate(_capture([0, 100, 100]))
