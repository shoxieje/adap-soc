# checks/attempts: #10

**Owner:** M2.

The worker stores a keyed CCCD digest in `onboarding_session.id_number_hash` and counts
sessions with the same digest across accounts in the last 24 hours, including the current
submission. A retake within the same session keeps one row. The cut is the existing
`retry_budgets.attempts_per_id_number_24h`; the check fails only above it. Missing
OCR identity or history gives `error`. Device and face histories are separate follow-ups.

**Contract:** a flagged pattern is non-`pass` (policy R4: AMBER, RED with R1/R2).
