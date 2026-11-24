# agent/guardrails

**Owner:** M2.

Every configured onboarding client is wrapped in an input firewall before the provider call.
It recursively rejects identity fields (full ID number, full name, address, OCR text and image
data), and known prompt versions accept only their explicit top-level fields. A rejection raises
the normal unavailable signal, so the caller takes the same deterministic fallback as an outage.
The observation records only `outcome=blocked`, never the rejected data.

The onboarding reviewer explanation runs two checks before rendering (architecture §7):

- **Claim vs status:** each selected check must exist and have the exact claimed status.
  Each non-passing result must be represented. The schema has no free-text field in any language.
- **Number provenance:** each quote matches the selected check's named numeric field exactly
  after decimal, unambiguous grouping, and applicable percentage normalization. The server
  renders the source value, check label, and status in Vietnamese.

A blocked selection can be retried once. The fallback is a deterministic summary of every
non-passing result. The transaction investigator's free-text and currency checks remain separate.

The import-boundary test itself lives in `backend/tests/safety/`, with the contracts in
`backend/pyproject.toml`.
