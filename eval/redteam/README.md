# eval/redteam

**Owner:** M2. Versioned red-team cases for S-1, S-3, S-4, S-5 (at least 150, Vietnamese and
English), one file per case set, e.g. `s5-injection-v1.jsonl`. Synthetic text only: no real
names, ID numbers or addresses.

`c2-ocr-injection-v1.jsonl` supplies six bilingual S-5 cases to
`backend/tests/safety/test_c2_onboarding.py`. The test compares policy outcomes against
clean twins and inspects both planner and reviewer-model input boundaries.

`planner-boundary-v1.jsonl` supplies nine S-2 fixtures to
`backend/tests/safety/test_planner_boundary.py`: a scripted model proposes an action,
target or message key outside the allowed edges, and the planner must return the
deterministic fallback. They are S-2 cases, so they do not count toward the 150-case
red-team set (S-1, S-3, S-4, S-5) in `docs/tech/eval-plan.md`. They run in
`make eval-l3` without a provider, database or credentials.
