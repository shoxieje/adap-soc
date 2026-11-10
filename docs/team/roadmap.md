# Roadmap: 5.5-week build (6-week window), brief-complete + six proof items

> Owner: Nguyễn Ngọc Quang · Window: **6 weeks** · Target: **done in 5.5 weeks** (W1–W5 + the first half of W6). The second half of W6 is buffer + final presentation.
> **Setup sprint S0 = Tue 2026-11-10 → Sun 2026-11-15. W1 Monday = 2026-11-16.** (Change the dates here if the PM's window differs.)
> **Scope rule:** every feature and dataset the [brief](../product/brief.md) names is in, plus the six proof items E1–E6 (PRD §4.4). There is no stretch list. If a week slips, raise it at the Friday sync and rebalance people, not scope.
> **Depth rule:** every brief item has a *thin real* version by C3 (real model or real code, measured once, even if weak). W5 deepens and tunes; it adds nothing new to the deployed system.

## Phases and sprints
Sprints are **one week**: planning on Monday (30 min), review = the Friday sync with a demo on the deployed URL.

| Phase | Sprint | Dates | Sprint goal | Checkpoint |
|---|---|---|---|---|
| 0 Setup | **S0** | 10–15 Nov | Nothing blocks W1: decisions made, repo live, data downloading | G0 (Sun) |
| 1 Skeleton | **S1** (W1) | 16–20 Nov | Contracts frozen; template with three roles deployed; a stub applicant runs through the graph | C0 (Wed) |
| 1 Skeleton | **S2** (W2) | 23–27 Nov | Deployed walking skeleton; batch runner on 100 applicants; first real checks swapped in | C1 (Wed) |
| 2 Build | **S3** (W3) | 30 Nov–4 Dec | Core checks real; guardrails in CI; first L2 run on real checks; every W4 item already started | C2 (Fri) |
| 2 Build | **S4** (W4) | 7–11 Dec | Every feature real; full L2 run (onboarding + transactions) on Wednesday, fixed by Friday | C3 (Fri) |
| 3 Harden | **S5** (W5) | 14–18 Dec | Operating points final; all L1 done; L3 green; rehearsal passed; freeze | C4 (Fri) |
| 4 Ship | **S6** (W6 ½) | 21–23 Dec | Final checkpoint run, report, slides, video | C5, C6 |

## Checkpoints
| # | When | Exit criteria (all on the **deployed URL** from C0) | Owner |
|---|---|---|---|
| G0 | Sun 15 Nov | Roster filled with hours; D-009 / D-013 / D-016 / D-021 decided; PM questions sent (PRD §9); repo live and everyone has access; CelebA-Spoof + SIDTD downloads started, IEEE-CIS competition joined; SIDTD access and licence verified (or fallback chosen); draft contracts circulated | Lead |
| C0 | Wed 18 Nov | Contracts frozen (tech design review); template app with applicant / reviewer / admin login deployed on the VM (16 GB); CI runs on PRs | Lead |
| C1 | Wed 25 Nov | **Walking skeleton:** login → upload CCCD + selfie → LangGraph (Postgres checkpointer on) → *stub* checks → policy → HITL queue → audit; batch runner on applicants v0.1 (100); L3 skeleton + import-boundary test in CI; nightly L2/L3 on the VM | Lead |
| C2 | Fri 4 Dec | **Core checks real:** quality, OCR, CCCD rules, face match, liveness, blacklist, duplicates, attempt pattern; PaySim model + SHAP; policy v1 + rule trace; claim check + provenance check v0. **Also started:** deepfake wired; forgery model first training run; investigator skeleton on real finance tools; applicants v0.5 (~200, all ten labels); first L2 run on real checks; VM memory smoke test | All |
| C3 | Fri 11 Dec | **Every feature real:** forgery classifier, graph features + IBM AML model, IEEE-CIS benchmark, investigator agent + alert view, drift monitor, reviewer console + admin + evidence page; applicants v1.0 (500); **full L2 run incl. transaction leg on Wed 9 Dec**, blocking defects fixed by Fri | All |
| C4 | Fri 18 Dec | **Freeze.** All L1 benchmarks done (incl. Elliptic) with CIs; operating points final (chosen on validation data); ablations run; full L3 red team green; load test passed; `make final-checkpoint` rehearsal passed on Thu 17 Dec | Lead |
| C5 | Mon–Tue 21–22 Dec | `make final-checkpoint` (L1 + L2 + L3 + audit replay) on frozen versions → results report + case ledger; demo dry run | All |
| C6 | Wed 23 Dec (midday) | Report, slides, backup video: **done** (5.5 weeks) | All |
| — | 23–25 Dec | Buffer → final presentation (**check against the course calendar**) | All |

## Week by week
| Week | Lead | M1 Document | M2 Biometrics + deploy | M3 Transactions & graph | M4 Product (web + API) |
|---|---|---|---|---|---|
| **S0** Setup | Decide LLM + cloud + template + deepfake set; PM questions; repo; **draft contracts** | Verify SIDTD access + licence; start MIDV-500 / MIDV-2020 / SIDTD downloads; card layout sketch | Start CelebA-Spoof + LFW downloads; cloud account + VM quote | Download PaySim, IBM AML HI-Small, Elliptic; **join IEEE-CIS** | Read the template; licence check; list what it lacks (roles, pgvector) |
| **W1** Foundations | Kickoff; **freeze contracts (Wed)**; LangGraph graph with stubs; policy skeleton; batch runner v0 | `gen_cccd.py` v0 as a library (watermarked); train / val / test split of card data | Provision VM; **deploy template (Tue)**; InsightFace local; **`gen_applicants.py` v0** (face manifest: tuning identities kept apart from L2 identities) | PaySim time split + EDA; `finance_tools` (Decimal); **shared L1 metrics harness** (false-alarm at fixed recall, bootstrap CIs) | Generate repo from the template; three roles; Postgres + pgvector; upload wizard v0 |
| **W2** Skeleton | **C1 (Wed)**; planner + VI message templates; Postgres checkpointer; L3 skeleton + import-boundary test in CI; nightly on the VM | Quality gate #1; OCR v1 (PaddleOCR + VietOCR); Tesseract baseline | Face match #5 (threshold on the LFW tuning split); model weights in Docker; CD pipeline; applicants v0.1 (100) | Velocity rules (B1); XGBoost #11 on PaySim; SHAP; alert table; **transaction replay job** | HITL queue + case view v0; audit log (hash-chained); encrypted image store |
| **W3** Core checks | Policy v1 + rule trace; **claim-vs-status check** (VI + EN); **provenance check v0**; **investigator skeleton**; first L2 run on real checks; retro | CCCD rules #3 + unit tests; OCR field parsing + field confidence; L1 OCR; blacklist #8; **forgery data + first training run** | Liveness #6; L1 on CelebA-Spoof; duplicate face #9 (pgvector); **attempt pattern #10**; **deepfake #7 wired**; applicants v0.5; **VM memory smoke test** | L1 #11 on PaySim test; IEEE-CIS pipeline + model (#11b); **investigator tools (read-only)**; graph feature spike on IBM AML (does it fit in memory?) | Reviewer console: scores, thresholds, confidence warnings, rule trace; decisions + reason codes; consent screen |
| **W4** Full features | Investigator agent complete; provenance check final; case memory across sessions; **full L2 run (Wed)**; ablation flags in the runner; **C3 (Fri)** | **Forgery classifier #4** final (SIDTD + synthetic + phone recaptures); combined forgery risk score; applicant set documents | Deepfake L1; per-condition FAR / FRR; applicants v1.0 (500); threshold validation | **Graph features #12** + **IBM AML model (#12b)**; L1 #11b IEEE-CIS; **drift monitor (E5)**; transaction leg of L2 | Applicant result page; transaction alert view (SHAP + graph evidence + investigator note); admin page; **evidence page (E6)** |
| **W5** Harden | Full L3 red team (≥ 150 cases, VI + EN); ablations (E3); rehearsal (Thu); **freeze (Fri)** | L1 #4 on SIDTD test; L1 #8 blacklist; miss analysis for document attacks | Load test on VM; **Elliptic benchmark (#12c)**; miss analysis for face attacks | L1 #12 / #12b final with CIs; operating points; results rows | Vietnamese copy polish; demo script; audit view + `verify-audit` + tamper demo |
| **W6** (½) Ship | **Final checkpoint run** (Mon); results report; dry run (Tue) | Results rows; report section | Backup video | Results rows; report section | Slides |

## Rhythm
- **Sprint planning** every Monday, 30 min: one sprint goal, committed items with acceptance criteria, capacity check.
- **Daily 15-min standup** (async in chat when people can't meet).
- **Weekly sync = sprint review** every Friday, with a demo on the deployed URL. Checkpoints that fall on a Wednesday (C0, C1) get a 15-min mid-week check.
- **Retro** at the end of W3 (after C2) and a short one after the freeze (C4).
- From C1: `make eval-l2` + `make eval-l3` run nightly on the VM against `main`; the summary is posted in the team channel.

## When a checkpoint slips
1. Say so at the next standup, not at the Friday sync.
2. Ship the *thin real* version to keep the checkpoint, and log the missing depth as a W5 item.
3. Rebalance people (the Lead decides). Scope stays.

## Left out on purpose (outside the brief, or the other side of an "or")
- Deterministic financial optimisation solver: the brief says graph model **or** solver, and we chose the graph model
- VNeID integration, NFC chip reading, active liveness, credit scoring: not in the brief's deliverables
