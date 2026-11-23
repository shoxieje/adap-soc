# agent/guardrails

**Owner:** M2.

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
