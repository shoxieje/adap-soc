# agent: the LLM layer

**Owner:** M2 (investigator agent and its tools: M3).

LLMs only plan, ask and explain. Code here never computes a number, never writes a `Decision`
and never approves, rejects or locks anything.

| Path | What |
|---|---|
| `llm.py` | The provider-neutral `LLMClient` interface and `DisabledLLM`. Models (D-009): Claude Opus for the demo and the final checkpoint, Gemini for the nightly runs, each member's own choice in development; one adapter module per provider, picked by `LLM_PROVIDER` and `LLM_MODEL` |
| `onboarding/` | LangGraph onboarding graph, planner (outputs only a `PlannerPlan` of `PlannerAction`s), explainer |
| `investigator/` | Alert investigation with registered read-only tools |
| `guardrails/` | Claim-vs-status check, number provenance, output schema, tool allow-list |
| `prompts/` | Versioned prompt texts: `prompts/<name>/vN.md`. Never edit an active version |

**Contract:** may import `ekyc.contracts.*` except `contracts.decision`, the standard library and
`langgraph`. Everything else arrives as an injected callable from `ekyc.service`. A violation
fails `make check` (import-linter contract S-13 in `backend/pyproject.toml`).

Every LLM call has a deterministic fallback, so the system gives the same outcomes with the LLM
off (eval-plan S-6).
