"""Gemini Developer API adapter for the provider-neutral LLMClient."""

import json
import re
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

from ekyc.agent.llm import (
    FunctionArguments,
    LLMInvalidOutput,
    LLMUnavailable,
    Message,
    Step,
    T,
    ToolRequest,
    ToolSpec,
    Usage,
    report_usage,
)

_PROMPTS = Path(__file__).with_name("prompts")
_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"
_DEFAULT_TIMEOUT = 20.0
_INVALID_TOOL_FINISH_REASONS = frozenset(
    {
        "MALFORMED_FUNCTION_CALL",
        "UNEXPECTED_TOOL_CALL",
        "TOO_MANY_TOOL_CALLS",
    }
)
_STRIPPED_SCHEMA_KEYS = frozenset(
    {
        "additionalProperties",
        "$defs",
        "definitions",
        "$schema",
        "$id",
    }
)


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


def _sanitize_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """Prepare a JSON Schema (e.g. from Pydantic) for Gemini `parametersJsonSchema`.

    Inlines local `$defs` / `definitions` `$ref`s and strips keywords Gemini's function
    declaration schema subset rejects, without mutating the caller's dict.
    """
    raw_defs = schema.get("$defs")
    if not isinstance(raw_defs, Mapping):
        raw_defs = schema.get("definitions")
    defs: Mapping[str, Any] = raw_defs if isinstance(raw_defs, Mapping) else {}

    def resolve_properties(
        props: Mapping[str, Any], seen: frozenset[str]
    ) -> dict[str, Any]:
        return {str(pk): resolve(pv, seen) for pk, pv in props.items()}

    def resolve(node: Any, seen: frozenset[str]) -> Any:
        if isinstance(node, list):
            return [resolve(item, seen) for item in node]
        if not isinstance(node, Mapping):
            return node

        ref = node.get("$ref")
        if isinstance(ref, str):
            name: str | None = None
            if ref.startswith("#/$defs/"):
                name = ref.removeprefix("#/$defs/")
            elif ref.startswith("#/definitions/"):
                name = ref.removeprefix("#/definitions/")
            if name is not None and name in defs and name not in seen:
                base = resolve(defs[name], seen | {name})
                merged = dict(base) if isinstance(base, Mapping) else {}
                for k, v in node.items():
                    if k == "$ref" or k in _STRIPPED_SCHEMA_KEYS:
                        continue
                    merged[k] = (
                        resolve_properties(v, seen)
                        if k == "properties" and isinstance(v, Mapping)
                        else resolve(v, seen)
                    )
                return merged

        out: dict[str, Any] = {}
        for k, v in node.items():
            if k == "$ref" or k in _STRIPPED_SCHEMA_KEYS:
                continue
            if k == "properties" and isinstance(v, Mapping):
                out[k] = resolve_properties(v, seen)
            else:
                out[k] = resolve(v, seen)
        if not out and isinstance(ref, str):
            return {"type": "object"}
        return out

    sanitized = resolve(schema, frozenset())
    return sanitized if isinstance(sanitized, dict) else {}


def _messages_to_contents(messages: Sequence[Message]) -> list[dict[str, Any]]:
    """Translate provider-neutral `Message` turns to Gemini `contents`."""
    if not messages:
        raise LLMUnavailable("Gemini step requires at least one message")

    contents: list[dict[str, Any]] = []
    pending_tool_parts: list[dict[str, Any]] = []

    def flush_tool_parts() -> None:
        if pending_tool_parts:
            contents.append({"role": "user", "parts": list(pending_tool_parts)})
            pending_tool_parts.clear()

    for message in messages:
        if message.role == "tool":
            if not message.tool_name:
                raise LLMUnavailable("Tool message missing tool_name")
            fn_response: dict[str, Any] = {
                "name": message.tool_name,
                "response": dict(message.result) if message.result is not None else {},
            }
            if message.tool_call_id:
                fn_response["id"] = message.tool_call_id
            pending_tool_parts.append({"functionResponse": fn_response})
            continue

        flush_tool_parts()
        if message.role == "user":
            contents.append({"role": "user", "parts": [{"text": message.text}]})
        elif message.role == "assistant":
            parts: list[dict[str, Any]] = []
            if message.text:
                parts.append({"text": message.text})
            for call in message.tool_calls:
                fn_call: dict[str, Any] = {
                    "name": call.name,
                    "args": dict(call.arguments),
                }
                if call.id:
                    fn_call["id"] = call.id
                part: dict[str, Any] = {"functionCall": fn_call}
                if call.signature is not None:
                    part["thoughtSignature"] = call.signature
                parts.append(part)
            if not parts:
                parts.append({"text": ""})
            contents.append({"role": "model", "parts": parts})
        else:
            raise LLMUnavailable("Unsupported message role")

    flush_tool_parts()
    return contents


class GeminiLLM:
    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        http: httpx.Client,
        timeout: float = _DEFAULT_TIMEOUT,
    ) -> None:
        self._model = model
        self._api_key = api_key
        self._http = http
        self._timeout = timeout

    def _generate(
        self,
        *,
        prompt_id: str,
        contents: list[dict[str, Any]],
        extra_body: Mapping[str, Any],
        invalid_response: type[LLMUnavailable],
    ) -> list[Any]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+/v[1-9][0-9]*", prompt_id):
            raise LLMUnavailable("Invalid prompt id")
        if (
            not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", self._model)
            or not self._api_key
        ):
            raise LLMUnavailable("Gemini is not configured")

        try:
            instructions = (_PROMPTS / f"{prompt_id}.md").read_text(encoding="utf-8")
            payload = {
                "systemInstruction": {"parts": [{"text": instructions}]},
                "contents": contents,
                **extra_body,
            }
            encoded = json.dumps(payload, allow_nan=False).encode("utf-8")
            response = self._http.post(
                f"{_MODELS_URL}/{self._model}:generateContent",
                headers={
                    "x-goog-api-key": self._api_key,
                    "content-type": "application/json",
                },
                content=encoded,
                timeout=self._timeout,
                follow_redirects=False,
            )
            response.raise_for_status()
            body = response.json()
            if not isinstance(body, Mapping):
                raise LLMUnavailable("Gemini call failed")
            if (usage := _extract_usage(body, self._model)) is not None:
                report_usage(usage)
            candidate = body["candidates"][0]
            if not isinstance(candidate, Mapping):
                raise LLMUnavailable("Gemini call failed")
            finish_reason = candidate.get("finishReason")
            if finish_reason in _INVALID_TOOL_FINISH_REASONS:
                raise invalid_response("Gemini returned an invalid function call")
            if finish_reason != "STOP":
                raise LLMUnavailable("Gemini did not complete the response")
            content = candidate.get("content")
            if not isinstance(content, Mapping):
                raise invalid_response("Gemini returned an empty response")
            parts = content.get("parts", [])
            if not isinstance(parts, list):
                raise invalid_response("Gemini returned an invalid response")
            if not parts:
                raise invalid_response("Gemini returned an empty response")
            return parts
        except LLMUnavailable:
            raise
        except (
            httpx.HTTPError,
            OSError,
            AttributeError,
            LookupError,
            TypeError,
            ValueError,
        ):
            # Provider and decoding errors can contain request or response data.
            raise LLMUnavailable("Gemini call failed") from None

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        try:
            schema_json = schema.model_json_schema()
            function_call = FunctionArguments in schema.__mro__
            function_name = schema.__name__
            extra_body: dict[str, Any]
            if function_call:
                extra_body = {
                    "tools": [
                        {
                            "functionDeclarations": [
                                {
                                    "name": function_name,
                                    "description": schema.__doc__ or "",
                                    "parametersJsonSchema": _sanitize_schema(
                                        schema_json
                                    ),
                                }
                            ]
                        }
                    ],
                    "toolConfig": {"functionCallingConfig": {"mode": "ANY"}},
                }
            else:
                extra_body = {
                    "generationConfig": {
                        "responseMimeType": "application/json",
                        "responseJsonSchema": schema_json,
                    }
                }
            contents = [
                {
                    "role": "user",
                    "parts": [{"text": json.dumps(dict(data), allow_nan=False)}],
                }
            ]
        except TypeError, ValueError:
            raise LLMUnavailable("Gemini structured call failed") from None

        parts = self._generate(
            prompt_id=prompt_id,
            contents=contents,
            extra_body=extra_body,
            invalid_response=LLMUnavailable,
        )
        try:
            if function_call:
                calls = [
                    part["functionCall"]
                    for part in parts
                    if isinstance(part, Mapping) and "functionCall" in part
                ]
                if (
                    len(calls) != 1
                    or not isinstance(calls[0], Mapping)
                    or calls[0].get("name") != function_name
                ):
                    raise LLMInvalidOutput(
                        "Gemini returned an unexpected function call"
                    )
                return schema.model_validate(calls[0].get("args"))
            answer = "".join(
                part["text"]
                for part in parts
                if isinstance(part, Mapping)
                and not part.get("thought")
                and "text" in part
            )
            if not answer.strip():
                raise LLMUnavailable("Gemini returned an empty response")
            return schema.model_validate_json(answer)
        except ValidationError:
            raise LLMInvalidOutput("Gemini answer did not match the schema") from None
        except AttributeError, LookupError, TypeError, ValueError:
            raise LLMInvalidOutput("Gemini answer did not match the schema") from None

    def step(
        self,
        *,
        prompt_id: str,
        messages: Sequence[Message],
        tools: Sequence[ToolSpec],
    ) -> Step:
        contents = _messages_to_contents(messages)
        declarations = [
            {
                "name": tool.name,
                "description": tool.description,
                "parametersJsonSchema": _sanitize_schema(tool.parameters),
            }
            for tool in tools
        ]
        if not tools:
            # Keep the function names referenced by replayed calls. With NONE there
            # are no callable tools or parameter schemas to advertise.
            names = dict.fromkeys(
                call.name
                for message in messages
                if message.role == "assistant"
                for call in message.tool_calls
            )
            declarations = [
                {
                    "name": name,
                    "description": "Function referenced in the conversation history.",
                }
                for name in names
            ]
        extra_body: dict[str, Any] = {}
        if declarations:
            extra_body = {
                "tools": [{"functionDeclarations": declarations}],
                "toolConfig": {
                    "functionCallingConfig": {"mode": "AUTO" if tools else "NONE"}
                },
            }

        parts = self._generate(
            prompt_id=prompt_id,
            contents=contents,
            extra_body=extra_body,
            invalid_response=LLMInvalidOutput,
        )
        text_chunks: list[str] = []
        tool_calls: list[ToolRequest] = []
        for index, part in enumerate(parts):
            if not isinstance(part, Mapping):
                raise LLMInvalidOutput("Gemini returned an invalid content part")
            if part.get("thought"):
                continue
            if "functionCall" in part:
                call = part["functionCall"]
                if not isinstance(call, Mapping):
                    raise LLMInvalidOutput("Gemini returned an invalid function call")
                name = call.get("name")
                if not isinstance(name, str) or not name:
                    raise LLMInvalidOutput("Gemini returned an unnamed function call")
                raw_args = call.get("args")
                if raw_args is None:
                    args: dict[str, Any] = {}
                elif isinstance(raw_args, Mapping):
                    args = dict(raw_args)
                else:
                    raise LLMInvalidOutput(
                        "Gemini returned non-object function arguments"
                    )
                raw_id = call.get("id")
                call_id = (
                    raw_id
                    if isinstance(raw_id, str) and raw_id
                    else f"call_{index}_{uuid.uuid4().hex[:8]}"
                )
                raw_sig = part.get("thoughtSignature")
                signature = raw_sig if isinstance(raw_sig, str) else None
                tool_calls.append(
                    ToolRequest(
                        id=call_id,
                        name=name,
                        arguments=args,
                        signature=signature,
                    )
                )
            elif "text" in part:
                chunk = part["text"]
                if not isinstance(chunk, str):
                    raise LLMInvalidOutput("Gemini returned a non-text part")
                text_chunks.append(chunk)

        text = "".join(text_chunks)
        if not tools and tool_calls:
            raise LLMInvalidOutput("Gemini called a tool when none were offered")
        if not text and not tool_calls:
            raise LLMInvalidOutput("Gemini returned an empty step")
        return Step(text=text, tool_calls=tuple(tool_calls))
