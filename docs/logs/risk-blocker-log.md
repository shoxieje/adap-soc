# Risk & blocker log (delivery)

> AI safety failure modes are in the [risk & safety register](../tech/risk-safety-register.md).

| ID | Raised | Type | Description | L | I | Mitigation | Owner | Due | Status |
|---|---|---|---|---|---|---|---|---|---|
| R-001 | 2026-11-10 | Risk | Scope is large (brief-complete + E1–E6) for a team of 4 (the plan was first sized for 5) | H | H | Template start; walking skeleton by W2 Wed; W4 items start in W3; thin-real rule (D-026); freeze end of W5 | Lead | W4 | Open |
| R-002 | 2026-11-10 | Risk | No public Vietnamese CCCD data | H | M | Synthetic generator in W1; also report OCR on MIDV-500 | M1 | W1 | Open |
| R-003 | 2026-11-10 | Risk | Pretrained face / liveness models weak on Vietnamese faces | M | M | Per-condition metrics; Vietnamese public face set (D-044); report honestly | M1 | W4 | Open |
| R-004 | 2026-11-10 | Risk | LLM output drifts into decisions, match claims or arithmetic | M | H | Schema-only planner; templates; provenance check; L3 in CI | M2 | W3 | Open |
| R-005 | 2026-11-10 | Risk | Integration or deploy breaks late | M | H | Contract changes called out in the PR and the affected owner told; the same compose stack runs locally from W1; nightly L2 on `main` from W2; deploy on Mon of W5, four days before the rehearsal | Lead | W2 | Open |
| R-006 | 2026-11-10 | Risk | A member drops out | M | M | README per module; lead can run any module | Lead | ongoing | Open |
| R-007 | 2026-11-10 | Risk | Dataset access / size (CelebA-Spoof is large; IEEE-CIS needs competition join; licences unconfirmed) | M | M | Start W1; use a stratified subset; licence check list in [data](../tech/data.md) | M1 / M3 | W1 | Open |
| R-008 | 2026-11-10 | Risk | Team mostly part-time | M | M | Capacity check every sprint; rebalance people across slices | Lead | ongoing | Open |
| R-010 | 2026-11-10 | Risk | The deploy host (the Lead's machine) is off, asleep or busy during the nightly run, the rehearsal or the final presentation | M | H | No sleep while plugged in; stack and `cloudflared` restart on boot; memory smoke test with all real models at C2 (W3); load test in W5; backup video (C6) | Lead | W3 | Open |
| R-011 | 2026-11-10 | Risk | LLM cost / rate limits for 500-applicant runs | M | M | Cache LLM responses in batch mode; nightly runs on Gemini; estimate the Opus cost of the final checkpoint from a 20-applicant Opus run in W4; budget in the registry | M2 | W2 | Open |
| R-013 | 2026-11-10 | Risk | Only 6 weeks; any slipped week has no slack | H | H | Checkpoints C0–C4 are hard; raise slips at the Friday sync; rebalance people; half-week buffer in W6 | Lead | ongoing | Open |
| R-014 | 2026-11-10 | Risk | M1 carries all seven image-based checks and both generators; W3 is the heaviest week | H | M | Pretrained reuse for #5–#7; M3 helps with dataset preparation in S0–W2; forgery training starts W3; check hours at each sprint planning | Lead | W1 | Open |
| R-012 | 2026-11-10 | Risk | Forgery model overfits SIDTD (non-Vietnamese layouts) | M | M | Add synthetic-CCCD forgeries to training and test; report separately | M1 | W5 | Open |
| R-015 | 2026-11-10 | Risk | The Lead reviews every PR and owns frontend + deploy: review becomes the bottleneck | H | H | Small PRs; two review windows a day (roadmap); M2 is technical deputy | Lead | W1 | Open |
| R-016 | 2026-11-10 | Risk | SIDTD access or licence blocks the forgery model | M | H | Verify in S0; fallback = own forgeries on synthetic cards + phone recaptures | M1 | S0 | Open |
| R-017 | 2026-11-10 | Risk | Graph features on ~5 M edges do not fit a laptop | M | M | Windowed pandas features; W2 spike before the W3 build. Spike AML-GRAPH/spike-01 (D-042): train's 3.2 M transactions are 573,336 distinct edges; the cumulative 6-day NumPy CSR graph is 0.039 GiB, builds in 6.1 s, queries take about 0.02 ms at p95; the process peak (2.20 GiB) is the CSV load. Before closing: the k = 4 cycle and k = 2 hop queries from the 500 highest out-degree nodes (max out-degree 14,230), the worst case random seeds rarely reach | M3 | W3 | Open |
| R-019 | 2026-11-10 | Risk | Roster empty: capacity per person unknown, so the allocation is unproven | H | H | Fill the roster in S0; first sprint planning does a capacity check | Lead | S0 | Closed |
| R-020 | 2026-11-10 | Risk | The agent, policy and case backend all sit with M2: the critical path runs through one member | M | H | Skeleton already runs end to end; C1 work starts in W1; the Lead pairs on integration; M3 can take the batch runner if M2 slips | Lead | W2 | Open |
