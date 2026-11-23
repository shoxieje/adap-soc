# checks/attempts: #10

**Owner:** M2.

The worker stores a keyed CCCD digest in `onboarding_session.id_number_hash` and counts
sessions with the same digest across accounts with `submitted_at > current.submitted_at - 24 h`
(no upper bound, so out-of-order workers cannot miss a threshold crossing), including the
current submission. A retake within the same session keeps one row and clears `id_number_hash`
when replacing captures. The cut is the existing `retry_budgets.attempts_per_id_number_24h`; the
check fails only above it. Missing OCR identity or history gives `error`. Device and face
histories are separate follow-ups.

**Contract:** a flagged pattern is non-`pass` (policy R4: AMBER, RED with R1/R2).
