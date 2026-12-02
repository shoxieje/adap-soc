"""A masked cluster id (PR 12) passes the copilot's output check as `converse` runs it
(`ekyc/agent/copilot/orchestrator.py`: `evidence_lines`, `present`, `output_guardrail(...,
natural=True)`): its last 3 characters are no ungrounded number and the id is no PII. Only
tests; role 2's code is not changed. No database."""

from datetime import datetime
from typing import Any

from app.aml_network import NetworkAlert
from app.chatbot import tools_analytics as t
from app.chatbot._common import ClockSnapshot, DayWindow
from ekyc.agent.copilot.evidence import collect_facts
from ekyc.agent.copilot.guardrails import evidence_lines, output_guardrail
from ekyc.agent.copilot.presentation import present
from ekyc.contracts.chatbot_api import ChatToolCall
from ekyc.risk.replay.clock import REPLAY_DAYS

TOOL = "get_aml_drift_and_network_overview"
AT = datetime(2022, 9, 8)


def _alert(case: str, account: str, score: float, to: str) -> NetworkAlert:
    return NetworkAlert(
        case_id=case,
        account_id=account,
        score=score,
        threshold=0.05,
        opened_at=AT,
        rules=["BURST_OUT"],
        features={},
        trace_id=None,
        transactions=[
            {
                "from_account": account,
                "to_account": to,
                "amount_paid": "10",
                "currency_paid": "US Dollar",
            }
        ],
    )


def _outputs() -> list[dict[str, Any]]:
    clock = ClockSnapshot(
        run_id="run", offset_days=0, last_day=REPLAY_DAYS[0], replay_days=REPLAY_DAYS
    )
    window = DayWindow(clock=clock, calendar_mode="file", file_days=(REPLAY_DAYS[0],))
    result = t.overview(
        window,
        [],
        [
            _alert("c1", "70/100428660", 0.9, "12/800912441"),
            _alert("c2", "12/800912441", 0.4, "3/8000ABC12"),
        ],
        top_clusters=5,
        fx_hash="h",
    ).as_dict()
    return [{"tool_name": TOOL, "result": result}]


def test_the_tool_gives_the_masked_id() -> None:
    [top] = _outputs()[0]["result"]["data"]["open_network_summary"]["top_clusters"]
    assert top["cluster_id"] == "•••••••••441"


def test_the_masked_id_is_a_fact_the_check_keeps() -> None:
    facts = collect_facts(_outputs())
    path = f"{TOOL}[0].open_network_summary.top_clusters[0].cluster_id"
    assert facts[path].text == "•••••••••441"
    assert any(line.endswith("`: •••••••••441") for line in evidence_lines(_outputs()))


def test_a_sentence_naming_the_masked_id_and_its_numbers_passes() -> None:
    draft = (
        "Cụm •••••••••441 có 2 cảnh báo mở, điểm cao nhất 0.9. "
        "Toàn mạng lưới có 2 cảnh báo mở trong 1 cụm."
    )
    checked = output_guardrail(draft, _outputs(), natural=True)
    assert checked["passed"], checked["issues"]
    assert checked["final_answer"] == draft


def test_a_wrong_id_digit_is_still_caught() -> None:
    draft = "Cụm •••••••••442 có 2 cảnh báo mở. Toàn mạng lưới có 1 cụm."
    checked = output_guardrail(draft, _outputs(), natural=True)
    assert not checked["passed"]
    assert {i["code"] for i in checked["issues"]} == {"UNGROUNDED_NUMBER"}


def test_the_answer_with_the_model_off_passes() -> None:
    outputs = _outputs()
    lines = evidence_lines(outputs)
    draft, _blocks, _citations, _followups = present(
        lines,
        [ChatToolCall(name=TOOL, status="ok", latency_ms=1)],
        [outputs[0]["result"]["meta"]["source"]],
    )
    checked = output_guardrail(draft, outputs, natural=True)
    assert checked["passed"], (checked["issues"], draft)
    # the model-off summary picks a few totals and names no cluster (role 2's
    # presentation); the id still reaches the model through the evidence lines
    assert any("•••••••••441" in line for line in lines)
