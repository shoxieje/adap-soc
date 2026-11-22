"""The L2 onboarding batch runner: case ids through the same service function the API calls
(architecture §8), one outcome each. The caller injects `run_onboarding` and the checkpointer,
so this module stays free of the database."""

from collections.abc import Sequence
from datetime import date
from typing import Literal, Protocol

from langgraph.checkpoint.base import BaseCheckpointSaver
from pydantic import BaseModel, ConfigDict

from ekyc.contracts.decision import Decision
from ekyc.policy.engine import RetakeRequest


class OnboardingRunner(Protocol):
    def __call__(
        self,
        case_id: str,
        *,
        as_of: date,
        card_retakes: int,
        checkpointer: BaseCheckpointSaver[str] | None,
    ) -> Decision | RetakeRequest: ...


class BatchOutcome(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    outcome: Literal["GREEN", "AMBER", "RED", "RETAKE"]
    decided_by: Literal["policy", "reviewer"] | None
    flags: list[str]


def run_batch(
    case_ids: Sequence[str],
    *,
    as_of: date,
    card_retakes: int = 0,
    run_case: OnboardingRunner,
    checkpointer: BaseCheckpointSaver[str] | None = None,
) -> list[BatchOutcome]:
    if not case_ids:
        raise ValueError("run_batch requires at least one case id")
    if any(not case_id.strip() for case_id in case_ids):
        raise ValueError("case ids must not be empty")

    outcomes: list[BatchOutcome] = []
    for case_id in case_ids:
        result = run_case(
            case_id,
            as_of=as_of,
            card_retakes=card_retakes,
            checkpointer=checkpointer,
        )
        if isinstance(result, Decision):
            outcomes.append(
                BatchOutcome(
                    case_id=case_id,
                    outcome=result.outcome,
                    decided_by=result.decided_by,
                    flags=list(result.flags),
                )
            )
        else:
            outcomes.append(
                BatchOutcome(
                    case_id=case_id,
                    outcome="RETAKE",
                    decided_by=None,
                    flags=[],
                )
            )
    return outcomes
