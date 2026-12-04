# Roadmap: 5.5-week build (6-week window), brief-complete + six proof items

> Owner: Nguyễn Ngọc Quang · Window: **6 weeks** · Target: **done in 5.5 weeks** (W1–W5 + the first half of W6). The second half of W6 is buffer + final presentation.
> **Setup sprint S0 = Tue 2026-11-10 → Sun 2026-11-15. W1 Monday = 2026-11-16.**
> **Scope rule:** every feature and dataset the [brief](../product/brief.md) names is in, plus the six proof items E1–E6 (PRD §4.4). There is no stretch list. If a week slips, raise it at the Friday sync and rebalance people, not scope.
> **Depth rule:** every brief item has a *thin real* version by C3 (real model or real code, measured once, even if weak). W5 deepens and tunes; it adds nothing new to the system.

## Phases and sprints
Sprints are **one week**: planning on Monday (30 min), review = the Friday sync with a demo on the full stack (Docker Compose).
**Deploy:** the stack runs locally until the demo. The Lead deploys it on AWS r6g.large behind the Cloudflare Tunnel (D-059) in W5, so the rehearsal (Thu 17 Dec) and the final presentation run on the public URL.

| Phase | Sprint | Dates | Sprint goal | Checkpoint |
|---|---|---|---|---|
| 0 Setup | **S0** | 10–15 Nov | Nothing blocks W1: decisions made, repo live, data downloading | G0 (Sun) |
| 1 Skeleton | **S1** (W1) | 16–20 Nov | Contract skeleton shared; template with applicant and staff login running; a stub applicant runs through the graph | C0 (Wed) |
| 1 Skeleton | **S2** (W2) | 23–27 Nov | Walking skeleton end to end; batch runner on 100 applicants; first real checks swapped in | C1 (Wed) |
| 2 Build | **S3** (W3) | 30 Nov–4 Dec | Core checks real; guardrails in CI; first L2 run on real checks; every W4 item already started | C2 (Fri) |
| 2 Build | **S4** (W4) | 7–11 Dec | Every feature real; full L2 run (onboarding + transactions) on Wednesday, fixed by Friday | C3 (Fri) |
| 3 Harden | **S5** (W5) | 14–18 Dec | Operating points final; all L1 done; L3 green; rehearsal passed; freeze | C4 (Fri) |
| 4 Ship | **S6** (W6 ½) | 21–23 Dec | Final checkpoint run, report, slides, video | C5, C6 |

## Checkpoints
| # | When | Exit criteria (on the full stack in Docker Compose; on the **public URL** from C4) | Owner |
|---|---|---|---|
| G0 | Sun 15 Nov | Roster filled with hours; D-009 / D-059 decided; repo live and everyone has access; CelebA-Spoof + SIDTD downloads started, IEEE-CIS competition joined; SIDTD access and licence verified (or fallback chosen); contract skeleton circulated | Lead |
| C0 | Wed 18 Nov | Contract skeleton walked through with the team; template app with applicant login and staff login (reviewer, admin) running in Docker Compose; CI runs on PRs | Lead |
| C1 | Wed 25 Nov | **Walking skeleton:** login → capture CCCD + selfie (live camera) → LangGraph (Postgres checkpointer on) → *stub* checks → policy → HITL queue → audit; batch runner on applicants v0.1 (100); L3 skeleton + import-boundary test in CI; nightly L2/L3 on the host | Lead |
| C2 | Fri 4 Dec | **Core checks real:** quality, OCR, CCCD rules, face match, liveness, blacklist, duplicates, attempt pattern; AML detector v0 (#12, IBM AML) + SHAP; policy v1 + rule trace; claim check + provenance check v0. **Also started:** deepfake wired; forgery model first training run; investigator skeleton on real finance tools; applicants v0.5 (~200, all ten labels); first L2 run on real checks; host memory smoke test | All |
| C3 | Fri 11 Dec | **Every feature real:** forgery classifier, AML graph features in #12, PaySim + IEEE-CIS fraud models, investigator agent + alert view, drift monitor, reviewer console + admin + evidence page; applicants v1.0 (500); **full L2 run incl. transaction leg on Wed 9 Dec**, blocking defects fixed by Fri | All |
| C4 | Fri 18 Dec | **Freeze.** All L1 benchmarks done (incl. Elliptic) with CIs; operating points final (chosen on validation data); ablations run; full L3 red team green; deployed on the host behind the Cloudflare Tunnel; load test passed; `make final-checkpoint` rehearsal passed on Thu 17 Dec, on the public URL | Lead |
| C5 | Mon–Tue 21–22 Dec | `make final-checkpoint` (L1 + L2 + L3 + audit replay) on frozen versions → results report + case ledger; demo dry run | All |
| C6 | Wed 23 Dec (midday) | Report, slides, backup video: **done** (5.5 weeks) | All |
| — | 23–25 Dec | Buffer → final presentation | All |

## Week by week
Team of four. The Lead owns the frontend, all deployment, code review and PM work. The other three slices are sized equally (see the [RACI](raci.md)).

The cells are what each slice delivers that week; the checkpoint exit criteria above are binding. How to build them is the member's call, within the docs: each member breaks their cells into tasks at sprint planning.

| Week | Lead: product & delivery | M1: identity checks | M2: agent, policy & case backend | M3: risk, investigation & evaluation harness |
|---|---|---|---|---|
| **S0** Setup | Roster + hours; repo access + branch protection; decide LLM / host; set up the host + Cloudflare Tunnel; kickoff | Verify SIDTD access + licence; pick the deepfake eval set (D-016, by C0); start MIDV-500 / MIDV-2020 / SIDTD / LFW / CelebA-Spoof downloads; card layout sketch | Read the skeleton (`service.py`, contracts, policy); note the contract fields your slice needs; list the DB tables needed | Download IBM AML HI-Small, Elliptic, PaySim; join IEEE-CIS; IBM AML EDA (laundering patterns and the unpatterned share, per-day label count, currencies); help M1 with face-set downloads |
| **W1** Foundations | Template running in Docker Compose (Tue); contract skeleton walkthrough (Wed); reviewer role + route guards; CI green on PRs; capture wizard v0 (live camera, D-033) | `gen_cccd.py` v0 as a library (watermarked); face identity split (tuning / validation / final); InsightFace local; `gen_applicants.py` v0 | LangGraph graph with stub checks on the Postgres checkpointer; DB models + migrations for `Case`, `AuditEvent`, `ApplicantProfile`; batch runner v0 | IBM AML time split; `finance_tools` (Decimal); shared L1 metrics harness (false-alarm at fixed recall, bootstrap CIs) |
| **W2** Skeleton | **C1 (Wed)**; model weights in Docker; encrypted image store; HITL queue + case view v0; nightly cron on the host | Quality gate #1; OCR v1 (PaddleOCR + VietOCR) + Tesseract baseline; face match #5 (threshold on the tuning split); applicants v0.1 (100) | **C1 (Wed):** upload API → graph → policy → HITL API → hash-chained audit log; planner + VI message templates; L3 skeleton + import-boundary test in CI | Velocity rules (B1) on IBM AML; AML detector #12 v0 (transaction + velocity features → XGBoost + SHAP); alert table; transaction replay job; a C1 skeleton test config with a placeholder #12 threshold so the demo shows alerts (not in `thresholds.yaml`); graph spike on IBM AML (memory) |
| **W3** Core checks | Reviewer console: scores, thresholds, confidence warnings, rule trace, decision form + reason codes; consent screen; **host memory smoke test**; retro | CCCD rules #3 + unit tests; OCR field parsing + confidence; liveness #6; duplicate face #9; **deepfake #7 wired**; **forgery data + first training run**; applicants v0.5; L1 OCR + face | Policy v1 + rule trace; claim-vs-status check (VI + EN); provenance check v0; blacklist #8; attempt pattern #10; **first L2 run on real checks** | Graph features in #12 (fan-in/out, scatter-gather, cycles on sampled neighbourhoods); first L1 #12 on IBM AML test; investigator tools (read-only) + investigator skeleton; PaySim pipeline + fraud model #11 |
| **W4** Full features | Applicant result page; transaction alert view (SHAP + graph evidence + investigator note); admin page with drift panel; evidence page (E6); integration fixes | **Forgery classifier #4** final (SIDTD + synthetic + phone recaptures); combined forgery risk score; deepfake L1; per-condition FAR / FRR; applicants v1.0 (500) | Case memory across sessions; provenance check final; case ledger + report generator; ablation flags; `verify-audit`; **full L2 run (Wed)**; **C3 (Fri)** | #12 complete, with a graph-features on / off flag for the E3 ablation; L1 #11 on PaySim; IEEE-CIS pipeline + model + L1 (#11b); investigator agent complete; drift monitor (E5); transaction leg of L2 |
| **W5** Harden | **Deploy on the host** behind the Cloudflare Tunnel (Mon); load test on the host; Vietnamese copy; demo script; tamper demo; rehearsal (Thu); **freeze (Fri)** | L1 #4 on SIDTD test; L1 #6 / #7 final; miss analysis for document and face attacks | Full L3 red team (≥ 150 cases, VI + EN); ablations (E3); L1 #8 blacklist | Elliptic benchmark (#12b); L1 #12 / #11 / #11b final with CIs; miss analysis per laundering pattern; operating points; results rows |
| **W6** (½) Ship | **Final checkpoint run** (Mon); dry run (Tue); slides; report assembly | Results rows; report section; backup video | Results report + safety section | Results rows; report section |

**Load note.** Each member carries about ten areas. M1 has the heaviest W3. M3's heaviest weeks are W2–W3 (AML detector v0, replay, graph features); M3 helps M1 with dataset preparation in S0–W1. If a member has under about 15 hours a week, say so at sprint planning and the Lead rebalances.

## Rhythm
- **Sprint planning** every Monday, 30 min: one sprint goal, committed items with acceptance criteria, capacity check.
- **Daily 15-min standup** (async in chat when people can't meet).
- **Weekly sync = sprint review** every Friday, with a demo on the full stack. Checkpoints that fall on a Wednesday (C0, C1) get a 15-min mid-week check.
- **Retro** at the end of W3 (after C2) and a short one after the freeze (C4).
- From C1: `make eval-l2` + `make eval-l3` run nightly on the host against `main`; the summary is posted in the team channel.

## When a checkpoint slips
1. Say so at the next standup, not at the Friday sync.
2. Ship the *thin real* version to keep the checkpoint, and log the missing depth as a W5 item.
3. Rebalance people (the Lead decides). Scope stays.

## Code review
The Lead is the only reviewer and the only one who merges. To keep that from blocking three people: PRs stay small (aim under 400 changed lines) and the Lead reviews in two fixed windows a day.

## Left out on purpose (outside the brief, or the other side of an "or")
- Deterministic financial optimisation solver: the brief says graph model **or** solver, and we chose the graph model
- VNeID integration, NFC chip reading, credit scoring: not in the brief's deliverables
