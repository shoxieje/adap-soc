# Risk & blocker log (delivery)

> AI safety failure modes are in the [risk & safety register](../tech/risk-safety-register.md).

| ID | Raised | Type | Description | L | I | Mitigation | Owner | Due | Status |
|---|---|---|---|---|---|---|---|---|---|
| R-001 | 2026-11-10 | Risk | Scope is large (brief-complete + E1–E6) for a part-time team of 5 | H | H | Template start; deployed skeleton by W2 Wed; W4 items start in W3; thin-real rule (D-026); freeze end of W5 | Lead | W4 | Open |
| R-002 | 2026-11-10 | Risk | No public Vietnamese CCCD data | H | M | Synthetic generator in W1; also report OCR on MIDV-500 | M1 | W1 | Open |
| R-003 | 2026-11-10 | Risk | Pretrained face / liveness models weak on Vietnamese faces | M | M | Per-condition metrics; consented team selfies; report honestly | M2 | W4 | Open |
| R-004 | 2026-11-10 | Risk | LLM output drifts into decisions, match claims or arithmetic | M | H | Schema-only planner; templates; provenance check; L3 in CI | Lead | W3 | Open |
| R-005 | 2026-11-10 | Risk | Integration or deploy breaks late | M | H | Contracts frozen W1 Wed; template deployed W1; nightly L2 on `main` from W2 | Lead | W2 | Open |
| R-006 | 2026-11-10 | Risk | A member drops out | M | M | README per module; lead can run any module | Lead | ongoing | Open |
| R-007 | 2026-11-10 | Risk | Dataset access / size (CelebA-Spoof is large; IEEE-CIS needs competition join; licences unconfirmed) | M | M | Start W1; use a stratified subset; licence check list in [data](../tech/data.md) | M2 / M3 | W1 | Open |
| R-008 | 2026-11-10 | Risk | Team mostly part-time | M | M | Capacity check every sprint; rebalance people across slices | Lead | ongoing | Open |
| R-009 | 2026-11-10 | Risk | Our reading of the "final checkpoint" differs from the PM's | M | H | Ask the PM in W1 (PRD §9) | Lead | W1 | Open |
| R-010 | 2026-11-10 | Risk | Cloud VM too small for OCR + face + liveness models together | M | M | 16 GB VM; memory smoke test at C2 (W3); load test in W5; lazy-load models; ONNX runtime | M2 | W3 | Open |
| R-011 | 2026-11-10 | Risk | LLM cost / rate limits for 500-applicant runs | M | M | Cache LLM responses in batch mode; budget in the registry | Lead | W2 | Open |
| R-013 | 2026-11-10 | Risk | Only 6 weeks; any slipped week has no slack | H | H | Checkpoints C0–C4 are hard; raise slips at the Friday sync; rebalance people; half-week buffer in W6 | Lead | ongoing | Open |
| R-014 | 2026-11-10 | Risk | M3 carries 3 transaction datasets plus the metrics harness, investigator tools, replay and drift monitor | H | M | One shared feature / eval pipeline for all three sets; Elliptic stays with M2; check M3's hours when the roster is filled and move IEEE-CIS to M2 if short | Lead | W1 | Open |
| R-012 | 2026-11-10 | Risk | Forgery model overfits SIDTD (non-Vietnamese layouts) | M | M | Add synthetic-CCCD forgeries to training and test; report separately | M1 | W5 | Open |
| R-015 | 2026-11-10 | Risk | The Lead's slice (agent, policy, guardrails, batch runner) has no second person | M | H | Name a deputy who pairs from W1 (RACI); four areas moved off the Lead (D-027) | Lead | W1 | Open |
| R-016 | 2026-11-10 | Risk | SIDTD access or licence blocks the forgery model | M | H | Verify in S0; fallback = own forgeries on synthetic cards + phone recaptures | M1 | S0 | Open |
| R-017 | 2026-11-10 | Risk | Graph features on ~5 M edges do not fit a laptop | M | M | Windowed pandas features; W3 spike before W4 build | M3 | W3 | Open |
| R-018 | 2026-11-10 | Risk | Buffer and presentation fall on 23–25 Dec | M | M | Check the course calendar in S0; move W1 if needed | Lead | S0 | Open |
| R-019 | 2026-11-10 | Risk | Roster empty: capacity per person unknown, so the allocation is unproven | H | H | Fill the roster in S0; first sprint planning does a capacity check | Lead | S0 | Open |
