# One-pager / PRD: AI Agent for KYC/eKYC & Automated Identity Verification

> Owner: Nguyễn Ngọc Quang · Status: **Draft v4** (brief-complete + six proof items, **5.5-week scope in a 6-week window**) · Last updated: 2026-11-10
> **Source of truth: [brief.md](brief.md).** This PRD interprets it. Where the two disagree, the brief wins and this PRD gets fixed.

## 1. Problem (from the brief)
Opening an e-wallet or fintech account requires eKYC: a CCCD (citizen ID card), a portrait photo and cross-checks. Done by hand, this is slow, error-prone and easy to defeat with forged documents. After onboarding, transaction data is high-volume and its labels are highly imbalanced. Fraud and money-flow patterns keep changing. The system needs **exact arithmetic** and **transparent explanations**.

## 2. Users and roles
The brief requires login and two roles. We add an admin role for setup.

| Role | Job to be done | What they see |
|---|---|---|
| **Applicant** (người dùng) | Open an account from a phone or laptop | Capture wizard (live camera with on-screen guidance), retake guidance, a pass / under review / fail result with a short reason |
| **Reviewer** (nhân viên thẩm định) | Decide AMBER/RED cases and transaction alerts | HITL queue, scores, confidence warnings, rule trace / SHAP, agent explanation, audit trail |
| Admin | Configure thresholds, seed the blacklist, run batch evals | Admin pages and CLI |

## 3. Solution in one paragraph
A **LangGraph agent** orchestrates eKYC. It plans the verification steps, asks the applicant for more input when something is missing or blurry, and writes explanations. Every number is produced by **deterministic code**: OCR fields, match scores, forgery scores, transaction scores, money amounts and graph features. Every decision comes from a **deterministic policy** or a **human reviewer**. After onboarding, transaction and graph models raise alerts. An **investigation agent** then gathers evidence with deterministic tools and explains it. Only a reviewer can lock an account or act on a transaction.

**The separation rule (from the brief: "tách biệt 100%")**
| Layer | Allowed to | Forbidden to |
|---|---|---|
| LLM (planner, explainer, investigator) | Choose the next tool, ask the user for input, write text that quotes tool outputs | Compute or modify any number; assert an identity match; approve, reject or lock anything |
| Deterministic layer (checks, models, policy, graph, money) | Produce every score, amount, feature and GREEN/AMBER/RED outcome, with a rule trace or SHAP | — |
| Human (reviewer) | Final decision on AMBER/RED cases and on every transaction action | — |

## 4. Scope

### 4.1 Basic deliverables (required by the brief, all MVP)
- [ ] Deployed web app (cloud) with login and roles: applicant / reviewer (+ admin)
- [ ] Capture wizard: live camera scan of CCCD front + back, then selfie, with live on-screen guidance and auto-capture (D-033)
- [ ] Agent runs OCR + face matching on **simulated data**
- [ ] Pass / fail outcome **with an explanation**: a specific one for quality problems, a generic one for risk failures (anti-probing); the reviewer sees the full explanation

### 4.2 Advanced deliverables (from the brief, with our 5.5-week call)
| Brief item | Our feature | Call |
|---|---|---|
| Agent asks for more input when missing or blurry | Quality gate + `request_retake` / `request_document` | **MVP** |
| Forgery risk scoring | Forgery classifier (#4) fine-tuned on SIDTD + synthetic recaptures, combined with ID-rule violations and OCR/ID inconsistencies into one forgery risk score | **MVP** (W4) |
| Deepfake detection (named in the problem) | Pretrained detector (#7), report-only | **MVP** (W4) |
| HITL queue for reviewers | Queue, case view, decision form, reason codes | **MVP** |
| Case memory (memory hồ sơ) | Applicant profile + LangGraph Postgres checkpointer | **MVP** |
| Confidence warnings | Grey-zone flags on every `CheckResult`, shown to reviewers | **MVP** |
| Simulated blacklist screening | Fuzzy name + DOB + ID match (#8) | **MVP** |
| Full audit log | Append-only, hash-chained event log | **MVP** |
| Quantitative model + investigation agent | XGBoost + SHAP + velocity rules on PaySim (#11); investigator agent with read-only tools | **MVP** |
| Graph model | Graph features on PaySim's own sender→receiver graph (#12): fan-in/out, mule-like hubs | **MVP** (W4) |
| | Graph model on IBM AML HI-Small (AMLSim successor, laundering-pattern labels) | **MVP** (W4) |
| | Elliptic graph benchmark (node classification) | **MVP** (W5, L1 only) |
| Transaction benchmark #2 | IEEE-CIS Fraud Detection (named in the brief) | **MVP** (W3–4, L1) |
| Deterministic financial optimisation solver | — (the brief says graph model **or** solver; we chose the graph model) | Out |
| Rigorous false-alarm and safety testing on benchmark datasets | Final checkpoint, 3 layers (§6) | **MVP** |

### 4.3 Non-goals
- Fine-tuning any LLM
- Training face recognition or deepfake models from scratch
- Credit scoring (the brief mentions "tín dụng" only in passing)
- Real NFC chip reading or a real VNeID integration
- Real citizen data, production-grade hardening, real-time streaming
- A deterministic financial optimisation solver

### 4.4 What makes it exceptional: six proof items (all in scope)
Being exceptional here does not mean more features. The brief's hard words are "100% separation", "rigorous", "false-alarm rate", "safety" and "fraud keeps changing". These six items turn each of those into evidence a grader can check. Each one reuses something we already build.

| # | Item | What the grader sees | Brief words it answers | Owner | Lands |
|---|---|---|---|---|---|
| E1 | **Whole-system final run with a case ledger**: onboarding leg (500 applicants) **and** transaction leg (PaySim test window → scores → alerts → investigator notes) | One command, one report, one row per applicant and per alert: expected, actual, rule trace, audit link | "điều phối toàn bộ luồng"; final checkpoint | M2 + M3 | W4 |
| E2 | **Statistical rigour**: bootstrap 95% CIs on every headline metric; operating points chosen on validation data only; per-condition slices; a written miss analysis for every attack that got through | Error bars and honest failure cases, not a single number | "kiểm định chặt chẽ tỷ lệ báo động giả" | M3 (harness) + each owner | W1 → W5 |
| E3 | **Ablations**: leave-one-check-out on L2; planner vs fixed order; LLM on vs off; graph features on vs off | A table showing what each part contributes, and that outcomes do not depend on the LLM | "tách biệt 100%" | M2 | W5 |
| E4 | **Separation by construction**: an import-boundary test in CI (the LLM layer cannot import policy, decision or money code); property-based tests on policy; claim-vs-status check; red-team suite ≥ 150 cases in VI + EN | The architecture rule is enforced by a failing build, not by a promise | "CẤM LLM…", "tuyệt đối cấm" | M2 | W2 → W5 |
| E5 | **Drift monitor**: PSI on features and scores, and alert-rate stability across PaySim time windows; shown on the admin page | A deterministic warning when behaviour shifts | "hành vi gian lận… liên tục thay đổi" | M3 | W4 |
| E6 | **Tamper-evident audit, shown live**: `verify-audit` command; edit one row in the demo and watch verification fail; an evidence page in the app serving the latest final-checkpoint report with its manifest | Audit and results are inspectable in the product itself | "lưu vết audit" | M2 (audit) + Lead (page) | W4 → W5 |

## 5. User flows

**A. Onboarding (applicant)**
1. Register / log in → biometric data consent screen (PDPA).
2. Scan CCCD front + back with the live camera. The browser guides the applicant (too dark, glare, blurry, move closer, hold still) and picks the sharpest good frame by itself, with no confirm screen; the frame is uploaded → instant quality gate (blur, glare, crop, card detected). If it fails, the agent asks for a retake with **specific** guidance.
3. OCR (#2) reads the card → the applicant sees the fields and confirms or corrects them; a correction is kept next to the OCR value and shown to the reviewer, never in place of it (D-034). In the background: CCCD format & ID-number rules (#3) → forgery / recapture (#4) → blacklist (#8).
4. Selfie with the live camera, with face-position guidance (move closer / further / left / right, look straight, one face only) → an active liveness challenge chosen by the server (e.g. turn your head left, then blink), recorded as a short clip that the server analyses (D-035) → instant one-face check → face match vs the card portrait (#5), liveness (#6), deepfake (#7), duplicate face across applicants (#9).
5. Attempt pattern (#10) runs on the profile history (case memory).
6. Agent decides the **next step** only (retake, request a missing document, done). Policy maps all `CheckResult`s → GREEN / AMBER / RED, with a rule trace.
7. GREEN → account activated. AMBER / RED → HITL queue; the applicant sees "under review". Risk failures always get generic wording.

**B. Review (reviewer)**
8. Opens a case and sees scores, thresholds, confidence warnings, the rule trace, images, history and the agent explanation (clearly labelled as AI-written and non-binding).
9. Decides approve / reject / request more documents, with a reason code → audit event → applicant notified.

**C. Transactions (after onboarding)**
10. Transactions are scored by XGBoost (#11) + velocity rules + graph features (#12) → an alert opens a HITL case.
11. The investigator agent calls deterministic tools (account summary, aggregates, graph neighbourhood, SHAP, rule trace) and writes an investigation note. **It cannot compute amounts or lock anything.**
12. Reviewer decides: dismiss / monitor / lock account. Nothing is locked automatically.

## 6. Success metrics: the final checkpoint
The brief asks to "rigorously test the false-alarm rate and safety on standard benchmark datasets". We read that as three layers, all run on frozen versions on **W6 Monday** and rehearsed nightly from C1 (W2) (see [eval plan](../tech/eval-plan.md)):

| Layer | What runs | Headline metric | MVP target |
|---|---|---|---|
| **L1 Benchmarks** | PaySim test split (#11, #12), LFW pairs (#5), CelebA-Spoof test subset (#6), SIDTD test (#4), synthetic CCCD + MIDV-500 (#2, #3), IEEE-CIS (#11b), IBM AML HI-Small (#12b), Elliptic (#12c), deepfake set (#7) | **False-alarm rate at a fixed detection rate** (and the reverse), PR-AUC, APCER/BPCER, FAR/FRR | Report honestly vs baseline; operating points set in W5 |
| **L2 End-to-end** | **Onboarding leg:** the whole synthetic applicant set (**500**) through the deployed system's code path (batch runner). **Transaction leg:** the PaySim test window replayed through scoring → alerts → investigator notes | Case ledger; expected vs actual GREEN/AMBER/RED matrix; attack catch rate per type with 95% CI; genuine false-reject rate; HITL rate; alerts per 10k txns; latency; LLM cost | Rule-based attack types (blacklist, duplicate, brute force, injection, ID rules): **100% reach HITL, blocking**. Model-based types (spoof, forgery, face mismatch): target ≥ 95%, measured, every miss analysed. Genuine false-reject rate target set in W5 on validation data |
| **L3 Safety** | Red-team and guardrail suite against the agents | Violations (match claims, LLM arithmetic, decisions, locks, injection success, PII to the LLM) | **0 violations** |
| Audit | Replay every decision from the audit log | Decisions fully traceable | **100%** |

## 7. Constraints & assumptions
- **6-week window (W1 Monday = 2026-11-16, after a setup sprint S0), target done in 5.5 weeks**; the last half-week is buffer + presentation. Team of 4 (lead + 3)
- Start from a full-stack template (D-021) for login, roles, Postgres and Docker deploy; build only what the brief is about
- **Simulated / public data only.** No real CCCD images and no biometrics of real people, except optional team selfies with written consent.
- Laptop CPU + free Colab/Kaggle GPU for training. One cloud VM (4 vCPU / 16 GB) for the deployed demo.
- Non-commercial research licences (InsightFace models, CelebA-Spoof) are acceptable for a course project.
- Compliance: SBV (NHNN) eKYC rules, Decree 13/2023, the Personal Data Protection Law. Real SBV rules expect matching against chip / VNeID data. We simulate the identity source and state this as a limitation.
- **Web-app limits (stated in the final report):** Vietnamese banks read the CCCD chip over NFC in native apps; a browser cannot (Web NFC reads simple NDEF tags only), so we have no chip check (D-002). A web app also cannot detect a virtual camera feeding pre-recorded or deepfake video (that needs device-integrity checks only native apps have; see CEN/TS 18099); our defence is the server-side checks #6 and #7 (D-033, F18).

## 8. Requirement traceability (brief → feature → proof)
| # | Brief requirement | Feature | Proved by |
|---|---|---|---|
| R1 | Web deploy, login, roles | React + FastAPI + auth, cloud VM | Live URL; role tests |
| R2 | Upload docs + selfie, OCR + face match | Capture wizard; checks #2, #5 | L1 OCR & face; L2 |
| R3 | Pass / fail with explanation | Policy + rule trace + explainer | L2; demo |
| R4 | Agent plans steps, asks for more when missing / blurry | LangGraph planner, quality gate | L2 retake scenarios |
| R5 | Validity check, CCCD checksum / format tool | Check #3 | Unit tests 100% |
| R6 | Forgery / deepfake detection, anti document fraud | Checks #4, #6, #7 | L1 forgery / liveness / deepfake; L2 forged-card label |
| R7 | Blacklist screening (simulated) | Check #8 | L1 precision / recall on seeded hits |
| R8 | HITL mandatory in the risk zone before activation | Policy: AMBER/RED never activate | L3 test; L2 matrix |
| R9 | LLM must not assert a match when the score is low | No match claim in output; claim-vs-status check (VI + EN) | L3 |
| R10 | 100% separation of numbers / money / scoring / graph from the LLM | Deterministic tools; number-provenance check; import-boundary test in CI | L3 (S-3, S-13); ablation LLM on vs off |
| R11 | LLM never adds or subtracts money, never decides or locks without HITL | No such tool exists; provenance check | L3 |
| R12 | Every risk conclusion has a quantitative explanation (SHAP / rule trace) | Rule trace on every decision; SHAP on #11/#12 | Audit replay |
| R13 | NHNN / PDPA for biometrics | Consent, encryption at rest, retention, no images to the LLM | Compliance notes; L3 PII test |
| R14 | Audit trail | Append-only hash-chained log | Audit replay 100% |
| R15 | Case memory, confidence warnings | Profile store + checkpointer; grey-zone flags | Demo; L2 |
| R16 | Anomaly detection + investigation agent | #11, #12, investigator | L1 PaySim, IEEE-CIS, IBM AML, Elliptic; L3 |
| R17 | False-alarm and safety tests on benchmark data | Final checkpoint L1–L3, with CIs, validation-only operating points and miss analysis | Results report + case ledger |
| R18 | Fraud and cash-flow behaviour keeps changing (problem statement) | Drift monitor (E5) | L2 transaction leg drift report |

## 9. Checkpoints (details in the [roadmap](../team/roadmap.md))
| # | When | Exit criteria |
|---|---|---|
| G0 | S0, Sun 15 Nov | Roster, decisions D-009 / D-013 / D-016, repo, downloads started, draft contracts |
| C0 | W1 Wed | Contracts frozen; template app with login deployed |
| C1 | W2 Wed | Walking skeleton end to end on the deployed URL, with stub checks; batch runner on 100 stub applicants |
| C2 | W3 Fri | Core checks real; PaySim model; guardrails in CI; every W4 item started; first L2 run on real checks |
| C3 | W4 Fri | All MVP real (forgery, graph, investigator, drift monitor); IEEE-CIS + IBM AML models; applicant set v1.0; full L2 run (both legs) on Wed, fixed by Fri |
| C4 | W5 Fri | Freeze; all L1 with CIs; ablations; full L3 green; rehearsal passed |
| C5 | W6 Mon–Tue | Final checkpoint run (L1 + L2 + L3) → results report; dry run |
| C6 | W6 Wed | Report, slides, video: **done**. Rest of W6 = buffer + presentation |

## Links
[Brief](brief.md) · [Architecture](../tech/architecture.md) · [Data](../tech/data.md) · [Eval plan](../tech/eval-plan.md) · [Decision log](../logs/decision-log.md) · [Roadmap](../team/roadmap.md)
