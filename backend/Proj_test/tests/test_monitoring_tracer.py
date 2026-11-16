from types import SimpleNamespace

from monitoring import tracer as tracer_module
from monitoring.tracer import MonitoringTracer


def _response(usage_metadata=None):
    message = SimpleNamespace(usage_metadata=usage_metadata)
    generation = SimpleNamespace(message=message)
    return SimpleNamespace(
        generations=[[generation]],
        llm_output=None,
    )


def test_llm_usage_is_recorded_per_call_and_in_turn_summary():
    tracer = MonitoringTracer("conversation-1", "turn-1")

    tracer.on_chat_model_start(
        {"kwargs": {"model": "test-model"}},
        [],
        run_id="llm-1",
    )
    tracer.on_llm_end(
        _response(
            {
                "input_tokens": 12,
                "output_tokens": 8,
                "total_tokens": 20,
            }
        ),
        run_id="llm-1",
    )

    completed = next(
        event for event in tracer.events
        if event["event_type"] == "llm_completed"
    )
    assert completed["metadata"]["input_tokens"] == 12
    assert completed["metadata"]["output_tokens"] == 8
    assert completed["metadata"]["total_tokens"] == 20
    assert completed["metadata"]["latency_ms"] is not None
    assert tracer.get_token_usage() == {
        "input_tokens": 12,
        "output_tokens": 8,
        "total_tokens": 20,
        "available": True,
    }


def test_missing_usage_is_not_reported_as_zero_tokens():
    tracer = MonitoringTracer("conversation-1", "turn-1")

    tracer.on_chat_model_start({}, [], run_id="llm-1")
    tracer.on_llm_end(_response(), run_id="llm-1")

    completed = next(
        event for event in tracer.events
        if event["event_type"] == "llm_completed"
    )
    assert completed["metadata"]["usage_available"] is False
    assert tracer.get_token_usage() == {
        "input_tokens": None,
        "output_tokens": None,
        "total_tokens": None,
        "available": False,
    }


def test_tool_lifecycle_and_events_are_saved_as_jsonl(tmp_path, monkeypatch):
    log_file = tmp_path / "logs" / "agent.jsonl"
    monkeypatch.setattr(tracer_module, "LOG_FILE", log_file)
    tracer = MonitoringTracer("conversation-1", "turn-1")

    tracer.on_tool_start(
        {"name": "lookup"},
        '{"query": "example"}',
        run_id="tool-1",
    )
    tracer.on_tool_end("result", run_id="tool-1")
    tracer.save_logs()

    assert [event["event_type"] for event in tracer.events] == [
        "tool_started",
        "tool_completed",
    ]
    assert tracer.events[0]["metadata"]["input"] == "[REDACTED]"
    assert tracer.events[1]["metadata"]["latency_ms"] is not None

    saved_events = log_file.read_text(encoding="utf-8").splitlines()
    assert len(saved_events) == 2
    assert '"turn_id": "turn-1"' in saved_events[0]
