import json
import time
import uuid

from datetime import datetime, timezone
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler


LOG_FILE = Path("logs/agent.jsonl")


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class MonitoringTracer(BaseCallbackHandler):
    def __init__(self, conversation_id, turn_id):
        self.conversation_id = conversation_id
        self.turn_id = turn_id
        self.events = []
        self.start_times = {}
        self.token_usage = {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
        }
        self.token_usage_complete = True
        self.llm_calls = 0
        self.tool_calls = 0

    def log_event(self, event_type, metadata=None):
        event = {
            "event_id": str(uuid.uuid4()),
            "timestamp": timestamp(),
            "conversation_id": self.conversation_id,
            "turn_id": self.turn_id,
            "event_type": event_type,
            "metadata": metadata if metadata is not None else {},
        }
        self.events.append(event)
        return event

    def save_logs(self):
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as file:
            for event in self.events:
                file.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")

    def get_token_usage(self):
        available = self.llm_calls > 0 and self.token_usage_complete
        return {
            "input_tokens": self.token_usage["input_tokens"] if available else None,
            "output_tokens": self.token_usage["output_tokens"] if available else None,
            "total_tokens": self.token_usage["total_tokens"] if available else None,
            "available": available,
        }

    def _start_call(self, run_id, event_type, metadata):
        self.start_times[str(run_id)] = (time.perf_counter(), timestamp())
        self.log_event(event_type, {"run_id": str(run_id), **metadata})

    def _finish_call(self, run_id):
        start = self.start_times.pop(str(run_id), None)
        if start is None:
            return {"started_at": None, "latency_ms": None}

        started_at = start[1]
        latency_ms = (time.perf_counter() - start[0]) * 1000
        return {
            "started_at": started_at,
            "latency_ms": round(latency_ms, 2),
        }

    @staticmethod
    def _extract_usage(response):
        message = None
        try:
            message = response.generations[0][0].message
        except (AttributeError, IndexError, TypeError):
            pass

        usage = getattr(message, "usage_metadata", None)
        if isinstance(usage, dict) and usage:
            return usage

        llm_output = getattr(response, "llm_output", None) or {}
        provider_usage = llm_output.get("token_usage", {})
        if not provider_usage:
            return {}

        return {
            "input_tokens": provider_usage.get(
                "input_tokens", provider_usage.get("prompt_tokens")
            ),
            "output_tokens": provider_usage.get(
                "output_tokens", provider_usage.get("completion_tokens")
            ),
            "total_tokens": provider_usage.get("total_tokens"),
        }

    def on_chat_model_start(
        self,
        serialized,
        messages,
        *,
        run_id,
        parent_run_id=None,
        **kwargs
    ):
        self.llm_calls += 1
        model = serialized.get("kwargs", {}).get("model")
        if model is None:
            model = (kwargs.get("invocation_params") or {}).get("model")
        self._start_call(
            run_id,
            "llm_started",
            {"model": model},
        )

    def on_llm_end(self, response, *, run_id, **kwargs):
        timing = self._finish_call(run_id)
        usage = self._extract_usage(response)
        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")
        total_tokens = usage.get("total_tokens")

        if (
            input_tokens is not None
            and output_tokens is not None
            and total_tokens is None
        ):
            total_tokens = input_tokens + output_tokens

        usage_available = (
            input_tokens is not None
            and output_tokens is not None
            and total_tokens is not None
        )

        if usage_available:
            self.token_usage["input_tokens"] += input_tokens
            self.token_usage["output_tokens"] += output_tokens
            self.token_usage["total_tokens"] += total_tokens
        else:
            self.token_usage_complete = False

        self.log_event(
            "llm_completed",
            {
                "run_id": str(run_id),
                **timing,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": total_tokens,
                "usage_available": usage_available,
            },
        )

    def on_llm_error(self, error, *, run_id, **kwargs):
        self._finish_call(run_id)
        self.token_usage_complete = False
        self.log_event(
            "llm_error",
            {
                "run_id": str(run_id),
                "error_type": type(error).__name__,
            },
        )

    def on_tool_start(
        self,
        serialized,
        input_str,
        *,
        run_id,
        parent_run_id=None,
        **kwargs
    ):
        self.tool_calls += 1
        self._start_call(
            run_id,
            "tool_started",
            {
                "tool_name": serialized.get("name"),
                "input": "[REDACTED]",
            },
        )

    def on_tool_end(self, output, *, run_id, **kwargs):
        self.log_event(
            "tool_completed",
            {
                "run_id": str(run_id),
                **self._finish_call(run_id),
            },
        )

    def on_tool_error(self, error, *, run_id, **kwargs):
        self.log_event(
            "tool_error",
            {
                "run_id": str(run_id),
                **self._finish_call(run_id),
                "error_type": type(error).__name__,
            },
        )
