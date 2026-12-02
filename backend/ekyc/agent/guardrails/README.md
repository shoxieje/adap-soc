# agent/guardrails

**Owner:** M2 (shared across onboarding, investigator, LLM input firewall, and reviewer copilot).

One package for every deterministic input/output check in `ekyc.agent`. Every public symbol is
re-exported from `ekyc.agent.guardrails` as well as from its submodule.

| Module | What it checks | Callers |
| --- | --- | --- |
| `claims.py` | `claims_match(claims, statuses)`: every non-passing onboarding check is represented and each claimed status matches its `CheckResult` exactly. | `ekyc.agent.onboarding.explainer` |
| `numbers.py` | `number_matches(quote, expected, *, ratio)`: exact single-quote match against a named field (decimals with `.`/`,`, unambiguous grouping, `%` vs ratio).<br>`numbers_come_from_tools(text, calls)`: strict spelling check that every number in an investigator note appears in its tool results (S-3).<br>`ungrounded_numbers(text, tool_results)`: prose provenance against JSON-able tool results (Vietnamese and English grouping `1.234.567` / `1,234,567`, decimals, `%` vs ratio, tool-style rounding, unsigned negative deltas; skips `ToolResponse.meta` and non-`ok` envelopes; ignores dates, rule/decision codes, legal references, and list ordinals). | `onboarding.explainer`, `copilot.evidence`, `investigator`, `investigator.wording`, rebuilt reviewer copilot |
| `wording.py` | Strict investigator lists: `VERDICT_WORDS`, `CAUSAL_WORDS`, `ACTION_WORDS`, `SUSPICION_WORDS`, `BANNED`, `CURRENCY_NAMES`, `fold`, `matched_words`, `has_banned_word`.<br>Targeted copilot checks (allowing AML law, STR explanations, reviewer statistics, and negations): `strip_accents`, `has_action_claim` (first-person/system action claims), `has_auto_lock_claim`, `has_action_advice` (recommendations to lock/dismiss/approve/change thresholds), `has_verdict_claim`. | `investigator.wording`, `copilot.guardrails`, `copilot.router`, rebuilt reviewer copilot |
| `pii.py` | `SENSITIVE_INPUT_FIELDS` and `contains_sensitive_field(value)`: recursive field-name firewall for every LLM call.<br>`find_pii(text)` and `contains_pii(text)`: detects 12-digit CCCD / 9-digit CMND, passport-like IDs, phone numbers, emails, unmasked `<bank>/<account>` IDs (masked IDs keeping only the last 3 characters like `•••••••••441` pass), image URIs, and sensitive field names in text (stripping invisible format characters). | `ekyc.agent.llm` (`ObservedLLM`), `copilot.evidence`, `copilot.guardrails`, `copilot.orchestrator`, `copilot.presentation`, `app.chatbot.turns` |

## Input firewall (`ObservedLLM` + `pii.py`)

Every configured LLM client is wrapped in `ObservedLLM` before the provider call. It recursively
rejects `SENSITIVE_INPUT_FIELDS` via `contains_sensitive_field`, and known prompt versions accept
only their explicit top-level fields. A rejection raises `LLMUnavailable` so the caller takes the
same deterministic fallback as an outage; the span records only `outcome=blocked`, never the
rejected data.

## Onboarding explanation (`claims.py` + `numbers.py`)

The onboarding reviewer explanation runs `claims_match` and `number_matches` before rendering
(architecture §7). A blocked selection can be retried once; the fallback is a deterministic
Vietnamese summary of every non-passing result.

## Import boundary

`ekyc.agent.guardrails` imports only the standard library, `pydantic_core`, and
`ekyc.contracts.check.CheckStatus`. The import-boundary test lives in `backend/tests/safety/`,
with the contracts in `backend/pyproject.toml`.
