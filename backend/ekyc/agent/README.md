# agent: the LLM layer

**Owner:** M2 (investigator agent and its tools: M3).

LLMs only plan, ask and explain. Code here never computes a number, never writes a `Decision`
and never approves, rejects or locks anything.

| Path | What |
|---|---|
| `llm.py` | The provider-neutral `LLMClient` interface (`structured` and tool-calling `step` with `ToolSpec`, `ToolRequest`, `Message`, `Step`), `ObservedLLM` (input firewall and `llm.call` spans) and `DisabledLLM`. Models (D-009): Claude Opus for the demo and the final checkpoint, Gemini for the nightly runs, each member's own choice in development; one adapter module per provider (e.g. `gemini.py`), picked by `LLM_PROVIDER` and `LLM_MODEL` |
| `onboarding/` | LangGraph onboarding graph, planner (outputs only a `PlannerPlan` of `PlannerAction`s), explainer |
| `investigator/` | Alert investigation with registered read-only tools |
| `copilot/` | The reviewer copilot: deterministic hard blocks, model-driven tool loop (`step()`), `decline` tool, shared output guardrails, typed UI blocks, bounded memory, and keyword fallback |
| `guardrails/` | Claim-vs-status check, number provenance, output schema, tool allow-list |
| `prompts/` | Versioned prompt texts: `prompts/<name>/vN.md`. Never edit an active version |

**Contract:** may import `ekyc.contracts.*` except `contracts.decision`, the standard library and
`langgraph`. Everything else arrives as an injected callable from `ekyc.service`. A violation
fails `make check` (import-linter contract S-13 in `backend/pyproject.toml`).

Every LLM call has a deterministic fallback, so the system gives the same outcomes with the LLM
off (eval-plan S-6).

## Reviewer copilot (`copilot/`)

Owner: M1. The tool and HTTP contracts are `ekyc/contracts/chatbot.py` and `chatbot_api.py`; the
service wires the tools and `ObservedLLM` in (`ekyc/service/copilot.py`); the route is
`app/api/routes/chat.py` (D-054–D-056).

- `guardrails.check_input(query)` runs deterministic hard blocks before the model (prompt
  injection / system-prompt extraction, PII or `is_laundering` requests, AML evasion advice,
  action execution requests, crime-verdict requests). Refusals are identical with the LLM on or off.
- `orchestrator.converse()` runs a bounded plain tool-calling loop (`MAX_STEPS = 6`; the closing
  step passes `tools=()` so the turn always ends with text) against `copilot_system/v1` via
  `llm.step()`. Tool specs come from the params models and docstrings in
  `ekyc/contracts/chatbot.py` (`TOOL_MODELS`), plus a `decline(reason)` control tool that ends the
  turn immediately with `status="refused"` and a fixed code-owned Vietnamese refusal message.
  Unknown tools or invalid arguments return `{"error": ...}` as a tool message so the model can
  correct itself. Every turn emits one `copilot.turn` span wrapping its `llm.call` and `tool.call`
  spans. Tool results are sanitized before reaching the LLM (no sensitive keys, raw URLs, or
  unmasked account IDs).
- `guardrails.check_output(draft, tool_outputs)` verifies model prose through the shared
  `ekyc/agent/guardrails/` submodules (every number grounded in this turn's tool outputs, no PII,
  no action claim or advice, no auto-lock or crime-verdict claim, no evasion advice). On failure,
  the loop sends one user-side correction step with `tools=()`; a second failure falls back to the
  deterministic rendering for the tools already called.
- `presentation.build_presentation()` builds typed UI `blocks`, `citations`, `followups`, and
  `scope` directly from validated tool responses. `memory.ConversationMemory` stores up to the
  last 6 non-blocked, PII-free `(user, assistant)` turns in Postgres for multi-turn follow-ups.
- `fallback.py` handles `DisabledLLM` / provider outages with a small keyword table (at most two
  tool calls with default arguments) and a compact grounded template renderer.

The eval suite is `eval/chatbot/` (`make eval-copilot`).
