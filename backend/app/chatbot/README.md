# `app/chatbot`: the reviewer copilot's tools and records

Owner: M3 (tools), M1 (the copilot that calls them). The LLM side is `ekyc/agent/copilot/` (its README); the route is
`app/api/routes/chat.py`; the decisions are D-054–D-056.

| Module | What it holds |
| --- | --- |
| `tools_analytics.py`, `_analytics_sql.py`, `_common.py` | The five analytics tools: alert summary, trends, top rules, channel and currency breakdown, drift and network. They read the current replay run's played days only |
| `tools_knowledge.py`, `rule_texts.py`, `glossary_texts.py` | The rule catalog and the AML glossary, from the code's own rules and thresholds. No database |
| `tools_legal.py`, `legal_corpus.py` | The legal texts word for word, from `data/manifests/legal-corpus-v1.json`, the only copy. No database |
| `registry.py` | Every tool by its contract name; an analytics call opens its own short session, closed when it returns |
| `memory.py` | The conversation context (bounded recent non-blocked turns): an unlocked read, and a save that succeeds only if no other turn saved first |
| `turns.py` | The `chat_turn` row and the reviewer's feedback on it. The question is not stored in `chat_turn`; PII in answers or comments is redacted via `ekyc.agent.guardrails.pii` |

Every tool only reads. Its answer is `{status, data, meta}` (`ekyc/contracts/chatbot.py`); a
failure is `status = error`, never an exception. The offline fakes of the analytics tools, for unit
tests and the eval, are `backend/tests/chatbot_fakes.py`.
