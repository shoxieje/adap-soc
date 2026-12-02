# `app/chatbot`: the reviewer copilot's tools and records

Owner: M3 (tools), M1 (the copilot that calls them). The LLM side is `ekyc/agent/copilot/` ([agent README](../../ekyc/agent/README.md)); the route is
`app/api/routes/chat.py`; the decisions are D-054–D-056.

| Module | What it holds |
| --- | --- |
| `tools_analytics.py`, `_analytics_sql.py`, `_common.py` | The five analytics tools: alert summary, trends, top rules, channel and currency breakdown, drift and network. They read the current replay run's played days only |
| `tools_knowledge.py`, `rule_texts.py`, `glossary_texts.py` | The rule catalog and the AML glossary, from the code's own rules and thresholds. No database |
| `tools_legal.py`, `legal_corpus.py` | The legal texts word for word, from `data/manifests/legal-corpus-v1.json`, the only copy. No database |
| `registry.py` | Every tool by its contract name; an analytics call opens its own short session, closed when it returns |
| `memory.py` | The conversation context (recent accepted turns per reviewer and session): an unlocked read, and a save that succeeds only if no other turn saved first |
| `turns.py` | The `chat_turn` row and the reviewer's feedback on it. The row records how the turn ended and its guardrail outcome. The shared PII check redacts flagged answer or feedback text |

`chat_conversation.context` keeps up to six recent turns with status `ok` or `empty`, each
with up to 500 characters of question text and 1,200 characters of answer text. The entries
remain until displaced by newer accepted turns or the conversation is deleted. There is no
time-based expiry. Blocked, declined, error and PII-flagged turns are excluded. The
`chat_turn` row and the audit event record outcomes for all completed turns without storing
the question or conversation transcript.

Every tool only reads. Its answer is `{status, data, meta}` (`ekyc/contracts/chatbot.py`); a
failure is `status = error`, never an exception. The offline fakes of the analytics tools, for unit
tests and the eval, are `backend/tests/chatbot_fakes.py`.
