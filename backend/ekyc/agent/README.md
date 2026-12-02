# agent: the LLM layer

**Owner:** M2 (investigator agent and its tools: M3).

LLMs only plan, ask and explain. Code here never computes a number, never writes a `Decision`
and never approves, rejects or locks anything.

| Path | What |
|---|---|
| `llm.py` | The provider-neutral `LLMClient` interface and `DisabledLLM`. Models (D-009): Claude Opus for the demo and the final checkpoint, Gemini for the nightly runs, each member's own choice in development; one adapter module per provider, picked by `LLM_PROVIDER` and `LLM_MODEL` |
| `onboarding/` | LangGraph onboarding graph, planner (outputs only a `PlannerPlan` of `PlannerAction`s), explainer |
| `investigator/` | Alert investigation with registered read-only tools |
| `copilot/` | AML reviewer chat input classification and evidence-checked output |
| `guardrails/` | Claim-vs-status check, number provenance, output schema, tool allow-list |
| `prompts/` | Versioned prompt texts: `prompts/<name>/vN.md`. Never edit an active version |

**Contract:** may import `ekyc.contracts.*` except `contracts.decision`, the standard library and
`langgraph`. Everything else arrives as an injected callable from `ekyc.service`. A violation
fails `make check` (import-linter contract S-13 in `backend/pyproject.toml`).

Every LLM call has a deterministic fallback, so the system gives the same outcomes with the LLM
off (eval-plan S-6).

## AML reviewer copilot guardrails (Module 2C)

The Phase 1 taxonomy and v1.2.0 JSON envelopes are in [chatbot/](../../../chatbot/).
The Phase 3 orchestrator calls `input_guardrail(query, session_id, last_day=...)` before
dispatch. Supply the replay cutoff in the calendar used by the query. An explicit ISO date
beyond that cutoff is refused. Refusal categories are checked before allowed topics.
The confidence field reflects rule matching and carries no calibrated probability.

Pass the current turn's actual Tool 2A/2B envelopes to `evidence_lines(tool_outputs)`.
It exposes approved fields of successful tools and filters sensitive fields and values.
Use these lines for model selection and for the deterministic answer when the model is disabled.
Pass only typed routing parameters and projected evidence to the model.
An example line is `` - `get_aml_summary[0].total_alerts`: 164 ``. The first index
identifies the tool call in `tool_outputs`. Further indices identify rows in its JSON.
Call `output_guardrail(draft_answer, tool_outputs)` and use its `final_answer` for the
reviewer response. The draft format is a list of such cited facts. This tightens the free-form
Markdown example in the Phase 1 contract, so each number, date and text claim can be checked
against its own field. Build any response tables or citations from the same verified fields.

The [copilot eval suite](../../../eval/chatbot/) exercises the API and compares returned facts with
captured tool JSON. The callable target for classification-only checks is
`ekyc.agent.copilot.guardrails:input_guardrail`.
