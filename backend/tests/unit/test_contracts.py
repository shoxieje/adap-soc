import pytest
from pydantic import ValidationError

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
