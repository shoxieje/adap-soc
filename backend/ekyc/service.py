"""The service layer: the one place that wires the agent, the checks and the policy together.

The API routes and `eval/run_batch.py` both call this, so the batch run exercises the same code
path as the deployed app (architecture §8). The agent never imports this module (S-13).
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
=======
from datetime import date

from ekyc.agent.llm import DisabledLLM, LLMClient
from ekyc.agent.onboarding.graph import build_onboarding_graph
from ekyc.checks.registry import ONBOARDING_CHECKS
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.decision import Decision
from ekyc.contracts.thresholds import Thresholds
from ekyc.policy.engine import POLICY_CODE_VERSION, RetakeRequest, evaluate
from ekyc.policy.thresholds import load_thresholds, thresholds_fingerprint


def run_onboarding(
    case_id: str,
    *,
    as_of: date,
    card_retakes: int,
    llm: LLMClient | None = None,
    thresholds: Thresholds | None = None,
    checkpointer: BaseCheckpointSaver[str] | None = None,
    thread_id: str | None = None,
) -> Decision | RetakeRequest:
    """`as_of` is the day of the card capture: the API passes the capture date, the batch
    runner the applicant set's date, so a rerun gives the same outcome on any day.
    `card_retakes` is how many card retakes policy R1b already asked for in this case."""
    th = thresholds if thresholds is not None else load_thresholds()

    def run_check(name: str, subject_id: str) -> CheckResult:
        return ONBOARDING_CHECKS[name].run(
            CheckInput(subject_id=subject_id, as_of=as_of), th.checks[name]
        )

    graph = build_onboarding_graph(
        check_order=list(ONBOARDING_CHECKS),
        run_check=run_check,
        llm=llm if llm is not None else DisabledLLM(),
        checkpointer=checkpointer,
    )
    final = graph.invoke(
        {"case_id": case_id, "results": [], "next_action": None},
        config={
            "recursion_limit": 100,
            "configurable": {"thread_id": thread_id or case_id},
        },
    )
    version = f"{POLICY_CODE_VERSION}+{thresholds_fingerprint(th)[:12]}"
    return evaluate(
        case_id,
        final["results"],
        th,
        card_retakes=card_retakes,
        policy_version=version,
    )
