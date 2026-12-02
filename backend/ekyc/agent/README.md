# agent: the LLM layer

**Owner:** M2 (investigator agent and its tools: M3).

LLMs only plan, ask and explain. Code here never computes a number, never writes a `Decision`
and never approves, rejects or locks anything.

| Path | What |
|---|---|
| `llm.py` | The provider-neutral `LLMClient` interface (`structured` and tool-calling `step` with `ToolSpec`, `ToolRequest`, `Message`, `Step`), `ObservedLLM` (input firewall and `llm.call` spans) and `DisabledLLM`. Models (D-009): Claude Opus for the demo and the final checkpoint, Gemini for the nightly runs, each member's own choice in development; one adapter module per provider (e.g. `gemini.py`), picked by `LLM_PROVIDER` and `LLM_MODEL` |
| `onboarding/` | LangGraph onboarding graph, planner (outputs only a `PlannerPlan` of `PlannerAction`s), explainer |
| `investigator/` | Alert investigation with registered read-only tools |
| `copilot/` | The reviewer copilot: question classification, tool planning, evidence-checked answers |
| `guardrails/` | Claim-vs-status check, number provenance, output schema, tool allow-list |
| `prompts/` | Versioned prompt texts: `prompts/<name>/vN.md`. Never edit an active version |

**Contract:** may import `ekyc.contracts.*` except `contracts.decision`, the standard library and
`langgraph`. Everything else arrives as an injected callable from `ekyc.service`. A violation
fails `make check` (import-linter contract S-13 in `backend/pyproject.toml`).

Every LLM call has a deterministic fallback, so the system gives the same outcomes with the LLM
off (eval-plan S-6).

## Reviewer copilot (`copilot/`)

Owner: M1. The tool and HTTP contracts are `ekyc/contracts/chatbot.py` and `chatbot_api.py`; the
service wires the tools in (`ekyc/service/copilot.py`); the route is `app/api/routes/chat.py`
(D-054–D-056).

- `input_guardrail(query, last_day=...)` classifies a question before any tool runs. Refusals
  (injection, personal data, evasion, verdicts, actions, invented future figures, personal advice,
  off-topic) are checked before the allowed topics. `last_day` is the replay's last day in the
  query's calendar; an explicit date after it is refused. `confidence` reflects rule matching,
  not a calibrated probability.
- `plan_tools` turns the question into tool calls with server-built arguments. When several are
  pending, the router LLM (`copilot_router/v2`) picks one by index from typed options; it never
  sees the reviewer's text or a free-text argument.
- `evidence_lines(tool_outputs)` projects the approved fields of successful tools, one line per
  fact, `` - `get_aml_summary[0].total_alerts`: 164 ``; personal data is filtered out. The
  summary LLM (`copilot_summary/v1`) sees only these lines.
- `output_guardrail(draft, tool_outputs)` checks every cited field and every number against those
  lines and falls back to the deterministic rendering (`presentation.present`) when anything fails.

Every LLM call falls back when the model is off, so answers are the same with `DisabledLLM`. The
eval is `eval/chatbot/` (`make eval-copilot`).
