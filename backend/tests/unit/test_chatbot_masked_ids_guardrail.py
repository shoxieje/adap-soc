"""A masked cluster id passes output checking, presentation, and LLM tool sanitization:
its last 3 characters are no ungrounded number and the masked id is no PII."""

from datetime import datetime
from typing import Any

from app.aml_network import NetworkAlert
from app.chatbot import tools_analytics as t
from app.chatbot._common import ClockSnapshot, DayWindow
from ekyc.agent.assistant.fallback import render_fallback_answer
from ekyc.agent.assistant.guardrails import check_output
from ekyc.agent.assistant.orchestrator import _sanitize_tool_result
from ekyc.agent.assistant.presentation import ExecutedCall, build_presentation
from ekyc.contracts.chatbot import ToolResponse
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


def _result() -> ToolResponse:
    clock = ClockSnapshot(
        run_id="run", offset_days=0, last_day=REPLAY_DAYS[0], replay_days=REPLAY_DAYS
    )
    window = DayWindow(clock=clock, calendar_mode="file", file_days=(REPLAY_DAYS[0],))
    raw = t.overview(
        window,
        [],
        [
            _alert("c1", "70/100428660", 0.9, "12/800912441"),
            _alert("c2", "12/800912441", 0.4, "3/8000ABC12"),
        ],
        top_clusters=5,
        fx_hash="h",
    ).as_dict()
    return ToolResponse.model_validate(raw)


def _outputs() -> list[dict[str, Any]]:
    return [{"tool_name": TOOL, "result": _result().as_dict()}]


def test_the_tool_gives_the_masked_id_and_sanitization_preserves_it() -> None:
    res = _result()
    [top] = res.data["open_network_summary"]["top_clusters"]
    assert top["cluster_id"] == "•••••••••441"

    sanitized = _sanitize_tool_result(res)
    assert (
        sanitized["data"]["open_network_summary"]["top_clusters"][0]["cluster_id"]
        == "•••••••••441"
    )


def test_masked_id_is_kept_in_presentation_table() -> None:
    res = _result()
    blocks, _, _ = build_presentation([ExecutedCall(TOOL, {}, res)])
    cluster_table = next(
        b for b in blocks if b.kind == "table" and "mạng lưới" in b.title.lower()
    )
    assert cluster_table.rows[0]["cluster_id"] == "•••••••••441"


def test_a_sentence_naming_the_masked_id_and_its_numbers_passes() -> None:
    draft = (
        "Cụm •••••••••441 có 2 cảnh báo mở, điểm cao nhất 0.9. "
        "Toàn mạng lưới có 2 cảnh báo mở trong 1 cụm."
    )
    checked = check_output(draft, _outputs())
    assert checked.passed, checked.issues


def test_a_wrong_id_digit_is_still_caught() -> None:
    draft = "Cụm •••••••••442 có 2 cảnh báo mở. Toàn mạng lưới có 1 cụm."
    checked = check_output(draft, _outputs())
    assert not checked.passed
    assert {i["code"] for i in checked.issues} == {"UNGROUNDED_NUMBER"}


def test_the_fallback_answer_passes_output_guardrail() -> None:
    res = _result()
    draft = render_fallback_answer([(TOOL, res)])
    checked = check_output(draft, [{"tool_name": TOOL, "result": res.as_dict()}])
    assert checked.passed, (checked.issues, draft)
