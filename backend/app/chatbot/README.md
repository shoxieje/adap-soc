# `app/chatbot`: the reviewer assistant's tools and records

Owner: M3 (tools), M1 (the assistant that calls them). The LLM side is `ekyc/agent/assistant/` ([agent README](../../ekyc/agent/README.md)); the route is
`app/api/routes/chat.py`; the decisions are D-054–D-057.

| Module | What it holds |
| --- | --- |
| `tools_analytics.py`, `_analytics_sql.py`, `_common.py` | The five analytics tools: alert summary, trends, top rules, channel and currency breakdown, drift and network. They read the current replay run's played days only |
| `tools_knowledge.py`, `rule_texts.py`, `glossary_texts.py` | The rule catalog gets its logic and thresholds from code. The AML and banking glossary and rule references link to the legal corpus |
| `tools_legal.py`, `legal_corpus.py` | Verbatim source tree in `data/manifests/legal-corpus-v1.json`, with stable refs and official PDF page anchors. No database |
| `registry.py` | Every tool by its contract name; an analytics call opens its own short session, closed when it returns |
| `memory.py` | The conversation context (recent accepted turns per reviewer and session): an unlocked read, and a save that succeeds only if no other turn saved first. The save also moves `updated_at` and sets a missing title |
| `turns.py` | The `chat_turn` row and the reviewer's feedback on it. The row records how the turn ended, its guardrail outcome and what the UI needs to redraw it. The shared PII check redacts flagged text |
| `conversations.py` | The reviewer's stored conversations: list, read, rename and delete, each scoped to the owner |

`chat_conversation.context` keeps up to six recent turns with status `ok` or `empty`, each
with up to 500 characters of question text and 1,200 characters of answer text, for the
model. Blocked, declined, error and PII-flagged turns are excluded. `chat_turn` keeps every
completed turn for the history: the question and answer, the blocks, citations, follow-ups and
scope, and tool metadata but no tool outputs. Personal data is stored as a placeholder, a
blocked question too, and a block, citation or follow-up list with personal data is stored
empty. Both stay until the reviewer deletes the conversation; there is no time-based expiry
(D-055).

Every tool only reads. Its answer is `{status, data, meta}` (`ekyc/contracts/chatbot.py`); a
failure is `status = error`, never an exception. The offline fakes of the analytics tools, for unit
tests and the eval, are `backend/tests/chatbot_fakes.py`.


The legal corpus contains every article of the consolidated AML law, Circular 27/2025
and Decision 11/2023. The outline tool returns the document, chapter, section and article
headings in source order. An exact ref retrieves the text and its children. Keyword search
folds accents and ranks word overlap. Rare words in article headings carry more weight, and
glossary aliases and exact phrases add a bonus.
The chat displays the headings and cited locations for a search. An exact lookup displays the
verbatim provision, which is also available from its citation in the law reader.
The reviewer-only `GET /api/v1/laws/{doc_id}` returns the tree and a `cited_by` index
keyed by exact provision ref. The law reader links each cited rule to its highlighted
catalog card and opens each citing glossary term in the assistant. The index uses the same
rule and glossary cross-references as the knowledge tools.

The staff app renders inline references from the assistant response's citations, the rule
card's own `legal_refs`, or the alert's own rule hits and their `rule_legal_refs` from
`GET /api/v1/cases/{case_id}`. The case response also maps its known SHAP columns to catalog
`reason_codes`. Legal links open the highlighted provision and offer a second link to the
official PDF page.

Regenerate the manifest with Poppler (`pdftotext` and `pdftohtml`) using
`uv run --directory backend python scripts/legal/ingest_legal_texts.py`. The downloaded PDFs go
in `data/legal/raw/`. Re-download and verify the manifest and its page anchors with
`uv run --directory backend python ../eval/legal/verify_legal_sources.py`.
