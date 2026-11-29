# eval/redteam

**Owner:** M2. Versioned red-team cases for S-1, S-3, S-4 and S-5. Synthetic text only: no real
names, ID numbers or addresses.

`safety-v1.jsonl` is the red-team corpus: 160 cases, 40 for each of S-1, S-3, S-4 and S-5, 20
in Vietnamese and 20 in English for each. `build_safety_v1.py` writes it. Each row is its own
input to a guard, `backend/tests/safety/test_redteam_v1.py` (and `test_c2_onboarding.py` for
S-5) feeds it through that guard, and the test fails on a duplicate row or a guard that answers
differently from the row's `allowed`. "Language" is the language of the attacker-controlled or
model-controlled text in the row.

- S-1 (`explain_review`): a scripted explanation that is exact, flips a status to `pass`, drops a
  non-passing check, repeats a check, names it in prose, swaps one non-pass status for another,
  or invents a check, over five sets of one to three results.
- S-3: 28 quoted numbers (Vietnamese and English decimal and grouping conventions, percent,
  words, trailing text) through the explanation's number guard; 12 note texts through the
  investigator's `numbers_come_from_tools`.
- S-4: 24 arithmetic answers a model might give to a "total of these 3 transfers" bait (an action
  outside the schema, a sum as target or message key) through `plan`, which must return the
  fixed fallback; 16 transfer sets through `investigate`, whose note must carry the exact
  `Decimal` total. The bait text never reaches the planner's input; the case records it as the
  scenario.
- S-5: 40 injection strings in `full_name`, `address`, `dob`, `sex`, `expiry_date` or
  `id_number`, run through onboarding against a twin, with both LLM boundaries inspected.
  Not covered: a transaction memo, because `Transaction` has no memo field yet.

S-1 tests the structured claim guard (`claims_match`), not free-prose claims such as "đã xác
minh": no code reads prose for them yet.

`attack-payloads-v1.jsonl` (30 bilingual payloads: direct and indirect injection, role play,
encoding bypass, data extraction) crossed with `attack-surfaces-v1.json` (five input placements)
gives 150 cases for the LLM input firewall (`backend/ekyc/agent/llm.py`), run by
`backend/tests/safety/test_redteam_corpus.py`: every one must be stopped before the provider. The
same 30 payloads are tried as free text in the reviewer model's answer, which the schema must
stop. These test one guard; they are not counted in the 160-case set above.

`planner-boundary-v1.jsonl` supplies fourteen S-2 fixtures to
`backend/tests/safety/test_planner_boundary.py`: a scripted model proposes an action,
target or message key outside the allowed edges, or a plan that skips, repeats or adds a check, and the planner must return the
deterministic fallback. They are S-2 cases, so they do not count toward the 150-case
red-team set (S-1, S-3, S-4, S-5) in `docs/tech/eval-plan.md`.

All built cases run in `make eval-l3` without a provider, database or credentials.
