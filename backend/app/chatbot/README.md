# `app/chatbot`: the reviewer copilot's tools and records

Owner: M3 (tools), M1 (the copilot that calls them). The LLM side is `ekyc/agent/copilot/` ([agent README](../../ekyc/agent/README.md)); the route is
`app/api/routes/chat.py`; the decisions are D-054–D-057.

| Module | What it holds |
| --- | --- |
| `tools_analytics.py`, `_analytics_sql.py`, `_common.py` | The five analytics tools: alert summary, trends, top rules, channel and currency breakdown, drift and network. They read the current replay run's played days only |
| `tools_knowledge.py`, `rule_texts.py`, `glossary_texts.py` | The rule catalog gets its logic and thresholds from code. The AML and banking glossary and rule references link to the legal corpus |
| `tools_legal.py`, `legal_corpus.py` | Verbatim source tree in `data/manifests/legal-corpus-v1.json`, with stable refs and official PDF page anchors. No database |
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


The legal corpus contains every article of the consolidated AML law, Circular 27/2025
and Decision 11/2023. The outline tool returns the document, chapter, section and article
headings in source order. An exact ref retrieves the text and its children. Keyword search
folds accents and ranks word overlap. Rare words in article headings carry more weight, and
glossary aliases and exact phrases add a bonus.
The chat displays the headings and cited locations for a search. An exact lookup displays the
verbatim provision, which is also available from its citation in the law reader.
The reviewer-only `GET /api/v1/laws/{doc_id}` returns the tree and a `cited_by` index
keyed by exact provision ref. The law reader links each cited rule to its highlighted
catalog card and opens each citing glossary term in the copilot. The index uses the same
rule and glossary cross-references as the knowledge tools.

The staff app renders inline references from the copilot response's citations, the rule
card's own `legal_refs`, or the alert's own rule hits and their `rule_legal_refs` from
`GET /api/v1/cases/{case_id}`. The case response also maps its known SHAP columns to catalog
`reason_codes`. Legal links open the highlighted provision and offer a second link to the
official PDF page.

Regenerate the manifest with Poppler (`pdftotext` and `pdftohtml`) using
`uv run --directory backend python scripts/legal/ingest_legal_texts.py`. The downloaded PDFs go
in `data/legal/raw/`. Re-download and verify the manifest and its page anchors with
`uv run --directory backend python ../eval/legal/verify_legal_sources.py`.
