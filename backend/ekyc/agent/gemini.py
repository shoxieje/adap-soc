"""Gemini Developer API adapter for the provider-neutral LLMClient."""

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

from ekyc.agent.llm import (
    FunctionArguments,
    LLMInvalidOutput,
    LLMUnavailable,
    T,
    Usage,
    report_usage,
)

_PROMPTS = Path(__file__).with_name("prompts")
_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"


def _opt_int(value: object) -> int | None:
    """Parse an optional non-boolean integer token count without raising."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _extract_usage(body: Mapping[str, Any], model: str) -> Usage | None:
    """Extract token usage from Gemini `usageMetadata` when any token count is present."""
    meta = body.get("usageMetadata")
    if not isinstance(meta, Mapping):
        return None
    prompt = _opt_int(meta.get("promptTokenCount"))
    candidates = _opt_int(meta.get("candidatesTokenCount"))
    thoughts = _opt_int(meta.get("thoughtsTokenCount"))
    if prompt is None and candidates is None and thoughts is None:
        return None
    return Usage(
        model=model,
        input_tokens=prompt or 0,
        output_tokens=(candidates or 0) + (thoughts or 0),
    )


class GeminiLLM:
    def __init__(self, *, model: str, api_key: str, http: httpx.Client) -> None:
        self._model = model
        self._api_key = api_key
        self._http = http

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+/v[1-9][0-9]*", prompt_id):
            raise LLMUnavailable("Invalid prompt id")
        if (
            not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", self._model)
            or not self._api_key
        ):
            raise LLMUnavailable("Gemini is not configured")

        try:
            instructions = (_PROMPTS / f"{prompt_id}.md").read_text(encoding="utf-8")
            schema_json = schema.model_json_schema()
            function_call = FunctionArguments in schema.__mro__
            function_name = schema.__name__
            output_config: dict[str, Any]
            if function_call:
                schema_json.pop("additionalProperties", None)
                output_config = {
                    "tools": [
                        {
                            "functionDeclarations": [
                                {
                                    "name": function_name,
                                    "description": schema.__doc__,
                                    "parametersJsonSchema": schema_json,
                                }
                            ]
                        }
                    ],
                    "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
                }
            else:
                output_config = {
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "responseJsonSchema": schema_json,
                    }
                }
            response = self._http.post(
                f"{_MODELS_URL}/{self._model}:generateContent",
                headers={"x-goog-api-key": self._api_key},
                json={
                    "systemInstruction": {"parts": [{"text": instructions}]},
                    "contents": [
                        {
                            "role": "user",
                            "parts": [
                                {"text": json.dumps(dict(data), allow_nan=False)}
                            ],
                        }
                    ],
                    **output_config,
                },
                timeout=20.0,
                follow_redirects=False,
            )
            response.raise_for_status()
            body = response.json()
            if (usage := _extract_usage(body, self._model)) is not None:
                report_usage(usage)
            candidate = body["candidates"][0]
            if candidate["finishReason"] != "STOP":
                raise LLMUnavailable("Gemini did not complete the response")
            parts = candidate["content"]["parts"]
            if function_call:
                calls = [
                    part["functionCall"] for part in parts if "functionCall" in part
                ]
                if len(calls) != 1 or calls[0]["name"] != function_name:
                    raise LLMInvalidOutput(
                        "Gemini returned an unexpected function call"
                    )
                return schema.model_validate(calls[0]["args"])
            answer = "".join(
                part["text"]
                for part in parts
                if not part.get("thought") and "text" in part
            )
            return schema.model_validate_json(answer)
        except ValidationError:
            raise LLMInvalidOutput("Gemini answer did not match the schema") from None
        except (
            httpx.HTTPError,
            OSError,
            AttributeError,
            LookupError,
            TypeError,
            ValueError,
        ):
            # Provider and validation errors can contain request or response data.
            raise LLMUnavailable("Gemini structured call failed") from None
