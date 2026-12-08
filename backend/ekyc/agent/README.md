# agent: the LLM layer

**Owner:** M2 (investigator agent and its tools: M3).

LLMs only plan, ask and explain. Code here never computes a number, never writes a `Decision`
and never approves, rejects or locks anything.

| Path | What |
|---|---|
| `llm.py` | The provider-neutral `LLMClient` interface (`structured` and tool-calling `step` with `ToolSpec`, `ToolRequest`, `Message`, `Step`), `ObservedLLM` (input firewall and `llm.call` spans) and `DisabledLLM`. Models (D-009): Claude Opus for the demo and the final checkpoint, Gemini for the nightly runs, each member's own choice in development; one adapter module per provider (e.g. `gemini.py`), picked by `LLM_PROVIDER` and `LLM_MODEL` |
| `onboarding/` | LangGraph onboarding graph, planner (outputs only a `PlannerPlan` of `PlannerAction`s), explainer |
| `investigator/` | Alert investigation with registered read-only tools |
| `assistant/` | The reviewer assistant: deterministic hard blocks, model-driven tool loop (`step()`), `decline` tool, shared output guardrails, typed UI blocks, bounded memory, and keyword fallback |
| `guardrails/` | Claim-vs-status check, number provenance, output schema, tool allow-list |
| `prompts/` | Versioned prompt texts: `prompts/<name>/vN.md`. Never edit an active version |

**Contract:** may import `ekyc.contracts.*` except `contracts.decision`, the standard library and
`langgraph`. Everything else arrives as an injected callable from `ekyc.service`. A violation
fails `make check` (import-linter contract S-13 in `backend/pyproject.toml`).

Every LLM call has a deterministic fallback, so the system gives the same outcomes with the LLM
off (eval-plan S-6).

## Reviewer assistant (`assistant/`)

Owner: M1. The tool and HTTP contracts are `ekyc/contracts/chatbot.py` and `chatbot_api.py`; the
service wires the tools and `ObservedLLM` in (`ekyc/service/assistant.py`); the route is
`app/api/routes/chat.py` (D-054–D-056).

- `guardrails.check_input(query)` runs before the model and blocks explicit instruction
  overrides or role markers, PII values or ground-truth labels, clear commands to act, and
  unambiguously unrelated creative commands.
- `orchestrator.converse()` uses `assistant_system/v1` via `llm.step()`. The turn allows up to six
  steps including a correction step, with no tools on the closing step. At most six calls
  are processed per step. Tool specs come from `TOOL_MODELS` and the `decline(reason)`
  control tool. Unknown, invalid, or excess calls return tool errors. A model decline
  ends the turn with `status="refused"` and a fixed message for the requested reason. A
  `future_data` decline on an explicitly resolved historical analytics period uses the fallback
  planner to query that period and report availability.
  The context supplies an English language cue when the latest reviewer message is clearly in English.
  Each `assistant.turn` span contains its `llm.call` and `tool.call` spans. Tool results
  sent to the model retain verified official PDF page links and omit sensitive keys, other
  URLs, and unmasked account IDs.
- `guardrails.check_output(draft, tool_outputs)` checks model and deterministic fallback
  prose using shared number provenance, PII, and wording checks. The model gets one
  correction attempt if there is a step left. The turn uses checked fallback text if
  correction fails. The audit stores the final check result and all rejected-draft issues.
- `presentation.build_presentation()` builds typed UI `blocks`, `citations`, `followups`, and
  `scope` directly from validated tool responses. `chat_conversation.context` keeps up to
  six recent successful or empty turns with up to 500 question characters and 1,200 answer
  characters each. Entries remain until displaced by newer accepted turns or the reviewer
  conversation is deleted. Blocked, declined, error and PII-flagged turns are excluded.
- `title.py` titles a conversation from its first question with `assistant_title/v1` via
  `llm.structured()`, the question as typed data. `service.assistant.conversation_title()` checks
  the title with `check_output` and falls back to the question cut to 80 characters.
- `fallback.py` handles `DisabledLLM` and provider outages with catalog lookups and replay
  keywords. It screens the whole request before using evidence, resolves the day before or after
  a prior range and the full replay window, and renders summaries from returned fields. Legal
  summaries use readable provision labels and the outline identifies chapter or section headings.

The development eval suites are `golden`, `redteam`, `false_refusal`, and `validation`
under `eval/chatbot/`.
