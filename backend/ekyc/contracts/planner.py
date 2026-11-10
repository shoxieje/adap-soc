"""PlannerAction: the ONLY thing the planner LLM may output. DRAFT until C0.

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
