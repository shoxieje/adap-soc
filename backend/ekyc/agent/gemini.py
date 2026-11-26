"""Gemini Developer API adapter for the provider-neutral LLMClient."""

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

from ekyc.agent.llm import LLMInvalidOutput, LLMUnavailable, T, Usage, report_usage

_PROMPTS = Path(__file__).with_name("prompts")
_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"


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
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "responseJsonSchema": schema.model_json_schema(),
                    },
                },
                timeout=5.0,
                follow_redirects=False,
            )
            response.raise_for_status()
            body = response.json()
            meta = body.get("usageMetadata") or {}
            if meta:  # no usage reported: nothing to count, rather than a fake zero
                report_usage(
                    Usage(
                        model=self._model,
                        input_tokens=int(meta.get("promptTokenCount") or 0),
                        output_tokens=int(meta.get("candidatesTokenCount") or 0)
                        + int(meta.get("thoughtsTokenCount") or 0),
                    )
                )
            candidate = body["candidates"][0]
            if candidate["finishReason"] != "STOP":
                raise LLMUnavailable("Gemini did not complete the response")
            answer = "".join(
                part["text"]
                for part in candidate["content"]["parts"]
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
