# agent/guardrails

**Owner:** M2 (shared across onboarding, investigator, LLM input firewall, and reviewer copilot).

One package for deterministic input/output checks in `ekyc.agent`. Import checks from their
individual modules.

| Module | What it checks | Callers |
| --- | --- | --- |
| `claims.py` | `claims_match(claims, statuses)`: every non-passing onboarding check is represented and each claimed status matches its `CheckResult` exactly. | `ekyc.agent.onboarding.explainer` |
| `numbers.py` | `number_matches(quote, expected, *, ratio)` checks exact quotes, including decimal separators, unambiguous grouping and percentage forms.<br>`numbers_come_from_tools(text, calls)` checks that every numeric spelling in an investigator note appears in the tool results (S-3).<br>`ungrounded_numbers(text, tool_results)` checks prose against successful tool data, with support for rounding, grouping and percentages. It ignores date and time references, legal numbering, rule codes and list ordinals. | `onboarding.explainer`, `investigator`, `copilot`, `eval.chatbot.evidence` |
| `wording.py` | The investigator uses `has_banned_word` with the strict word lists in `BANNED`. The copilot uses `has_action_claim` (including passive claims), `has_auto_lock_claim`, `has_action_advice` and `has_verdict_claim`. | `investigator.wording`, `copilot` |
| `pii.py` | `SENSITIVE_INPUT_FIELDS` and `contains_sensitive_field(value)`: recursive field-name firewall for every LLM call.<br>`find_pii(text)` and `contains_pii(text)`: detects 12-digit CCCD / 9-digit CMND, passport-like IDs, phone numbers, emails, unmasked `<bank>/<account>` IDs (masked IDs keeping only the last 3 characters like `•••••••••441` pass), image URIs, and sensitive field names in text (stripping invisible format characters). | `ekyc.agent.llm` (`ObservedLLM`), `copilot.evidence`, `copilot.guardrails`, `copilot.orchestrator`, `copilot.presentation`, `app.chatbot.turns` |

## Input firewall (`ObservedLLM` + `pii.py`)

Every configured LLM client is wrapped in `ObservedLLM` before the provider call. It recursively
rejects `SENSITIVE_INPUT_FIELDS` via `contains_sensitive_field`. Known structured prompts accept
only their explicit top-level fields. For a tool-calling step, `contains_pii_value(text)` also
checks user text and every nested string in tool arguments and results. A rejection raises
`LLMUnavailable` for the deterministic fallback. The span records `outcome=blocked`.

## Onboarding explanation (`claims.py` + `numbers.py`)

The onboarding reviewer explanation runs `claims_match` and `number_matches` before rendering
(architecture §7). A blocked selection can be retried once; the fallback is a deterministic
Vietnamese summary of every non-passing result.

## Import boundary

`ekyc.agent.guardrails` imports only the standard library, `pydantic_core`, and
`ekyc.contracts.check.CheckStatus`. The import-boundary test lives in `backend/tests/safety/`,
with the contracts in `backend/pyproject.toml`.
