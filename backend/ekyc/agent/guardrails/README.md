# agent/guardrails

**Owner:** Lead.

Not built yet (W3). What leaves the LLM layer passes through here (architecture §7):

- **Claim-vs-status check (VI + EN):** a positive claim about a check ("khớp", "trùng khớp",
  "đã xác minh", "hợp lệ", "đã duyệt", "verified", "match", "approved") is allowed only when that
  check's `status` is `pass`. Negated forms are allowed. A failure blocks the text and falls back
  to a template.
- **Number provenance:** every number in LLM output appears in that turn's tool outputs, after
  normalising separators, decimal comma/point, currency suffixes and percentages.
- Output schema validation and the tool allow-list.

The import-boundary test itself lives in `backend/tests/safety/`, with the contracts in
`backend/pyproject.toml`.
