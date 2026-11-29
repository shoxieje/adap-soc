"""PlannerAction: the ONLY thing the planner LLM may output.

There is no approve, reject or lock action, and there never will be (eval-plan S-2).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict


class PlannerAction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    action: Literal["run_check", "request_retake", "request_document", "finish"]
    target: str
    # A key into the approved message templates. The LLM fills only the template's allowed slots.
    user_message_key: str


class PlannerPlan(BaseModel):
    """What the planner returns at a planning point: a `run_check` for every check it starts
    now, or one `finish` once every check has run."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    actions: list[PlannerAction]
