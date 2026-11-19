# PRD: Agentic KYC/AML

**eKYC onboarding and anti-money-laundering investigation with an AI agent that never decides**

> Owner: Nguyễn Ngọc Quang · Status: **Draft v1** (for C0 review, W1 Wed 2026-11-18) · Last updated: 2026-11-13
> **Source of truth: [brief.md](brief.md).** This PRD interprets it. Where the two disagree, the brief wins and this PRD gets fixed.
> The brief's title is "AI Agent KYC/eKYC & Xác minh Danh tính Tự động". We call the project **Agentic KYC/AML** because the brief asks for both halves: identity verification at onboarding (KYC) and, after it, transaction monitoring for fraud and money laundering with an investigation agent (AML). The scope is the brief's, unchanged.
> Course deliverables: [Brief](brief.md) · **PRD** (this file) · Wireframe / UI flow (next deliverable) · GitHub repo AI log setup ([logs](../logs/), [model & prompt registry](../tech/model-prompt-registry.md)).

## 1. Problem (from the brief)
**KYC.** Opening an e-wallet or fintech account requires eKYC: a CCCD (citizen ID card), a portrait photo and cross-checks. Done by hand, this is slow, error-prone and easy to defeat with forged documents, printed or replayed faces and deepfakes.

**Transaction monitoring (fraud + AML).** After onboarding, transaction data is high-volume and its labels are highly imbalanced (positives range from about 0.1% of transactions in PaySim and IBM AML to a few percent in IEEE-CIS). Fraud and money-flow patterns keep changing. Fraud often shows in a single abnormal transaction; money is laundered through patterns that a single transaction does not show: fan-in to mule accounts, fan-out, cycles, layering. The system needs **exact arithmetic** and **transparent explanations**, and it must not lock an account or act on a transaction without a human.

**Why an agent, and why it must not decide.** The flow has many steps, and the next step depends on what went wrong (a blurry card, a missing back side, a grey-zone face score). An LLM can plan those steps, talk to the applicant and explain evidence to a reviewer. It cannot be trusted with numbers or decisions. The brief makes that a hard constraint.

## 2. Users and roles
The brief requires login and two roles: applicant and reviewer. An admin is a reviewer with one extra permission, for setup (D-037). Applicants use the main site; staff use a separate `admin` site.

| Role | Job to be done | What they see |
|---|---|---|
| **Applicant** (người dùng) | Open an account from a phone or laptop | Capture wizard (live camera with on-screen guidance), retake guidance, a "verified" or "under review" result, never the scores or the reasons |
| **Reviewer** (nhân viên thẩm định) | Decide AMBER/RED onboarding cases and money-laundering alerts | HITL queue, reason flags, scores, confidence warnings, rule trace / SHAP, agent explanation, audit trail |
| Admin (a reviewer with the admin flag) | Manage users, configure thresholds, seed the blacklist, run batch evals, watch drift | Admin pages on the staff site, and the CLI |

## 3. Solution
A **LangGraph agent** orchestrates eKYC. It plans the verification steps, asks the applicant for more input when something is missing or blurry, and writes explanations. Every number is produced by **deterministic code**: OCR fields, match scores, forgery scores, transaction scores, money amounts and graph features. Every decision comes from a **deterministic policy** or a **human reviewer**. After onboarding, transaction monitoring scores every transaction with a deterministic money-laundering detector, the project's top transaction priority, and raises alerts; a fraud detector is benchmarked offline. An **investigation agent** then gathers evidence with deterministic read-only tools and explains it. Only a reviewer can lock an account or act on a transaction.

**How an onboarding decision is made**
```mermaid
flowchart LR
  A["Applicant scans<br/>card + selfie"] --> M["Check models<br/>each gives a score"]
  M --> P["Fixed rules<br/>GREEN / AMBER / RED<br/>+ the reasons"]
  P -->|GREEN| G["Account activated"]
  P -->|AMBER or RED| R["Reviewer decides"]
  AI["AI assistant"] -.->|guides the applicant,<br/>asks for retakes| A
  AI -.->|writes a summary| R
```

| Who | What it does | Example |
|---|---|---|
| **Check models** (M1; blacklist and attempt checks: M2) | Measure one thing each and give a score | Face match 0.41 out of 1; forgery 0.92 |
| **Fixed rules** (M2) | Turn the scores into a colour and the reasons for it. A plain algorithm: the same scores always give the same answer | Forgery above its limit → RED, reason "forged document" |
| **AI assistant** | Guides the applicant, asks for a retake when a photo is blurry, writes a summary for the reviewer. **Never decides** | "Please retake the photo of the card back: there is glare" |
| **Reviewer** | Makes the final call on every AMBER and RED case | Approves, rejects or asks for more documents |

| Colour | Meaning | What happens |
|---|---|---|
| **GREEN** | Every check is clean | Account activated automatically |
| **AMBER** | The system is not sure (e.g. a borderline face match, a possible deepfake) | A reviewer looks and decides |
| **RED** | Evidence of fraud (e.g. blacklisted, forged card, same face under another ID) | A reviewer confirms and decides |

The applicant sees only "verified" or "under review", never the scores or the reasons, so an attacker cannot learn which check caught them.

**The separation rule (from the brief: "tách biệt 100%")**
| Layer | Allowed to | Forbidden to |
|---|---|---|
| LLM (planner, explainer, investigator) | Choose the next tool, ask the user for input, write text that quotes tool outputs | Compute or modify any number; assert an identity match; approve, reject or lock anything |
| Deterministic layer (checks, models, policy, graph, money) | Produce every score, amount, feature and GREEN/AMBER/RED outcome, with a rule trace or SHAP | — |
| Human (reviewer) | Final decision on AMBER/RED cases and on every transaction action | — |

**Goals**
| # | Goal | Measured by (§6) |
|---|---|---|
| G1 | A genuine applicant finishes onboarding on a phone without help. Rule-based attacks never reach GREEN; forged and spoofed applicants are caught at a measured rate (target ≥ 95%) | L2: genuine false-reject rate; attack catch rate per type with 95% CI |
| G2 | Money-laundering alerts are useful to a reviewer: a fixed alert budget, as much laundering caught within it as possible, and a quantitative explanation on every alert. Fraud detection is measured the same way offline | L1, per detector: recall and precision at the operating point, PR-AUC, false-alarm rate at recall = 80%; AML on IBM AML and Elliptic, fraud on PaySim and IEEE-CIS; recall per laundering pattern; SHAP on every alert |
| G3 | The LLM cannot decide, compute or leak, and the system works the same with it switched off | L3: 0 violations; ablation LLM on vs off gives identical outcomes |
| G4 | Every decision can be replayed and checked | Audit replay 100%; `verify-audit` |

## 4. Scope

### 4.1 Basic deliverables (required by the brief, all MVP)
- [ ] Deployed web app (cloud) with login and roles: applicant / reviewer (admin = reviewer + flag)
- [ ] Capture wizard: live camera scan of CCCD front + back, then a selfie liveness clip, with live on-screen guidance and auto-capture (D-033, D-035)
- [ ] Agent runs OCR + face matching on **simulated data**
- [ ] Pass / fail outcome **with an explanation**: a specific one for quality problems, a generic one for risk failures (anti-probing: an attacker must not learn which check failed or by how much); the reviewer sees the full explanation

### 4.2 Advanced deliverables (from the brief, with our 5.5-week call)
The product has two feature groups that share the HITL queue, the audit log and the evaluation harness:
- **Identity verification (KYC):** the onboarding checks #1–#10, run once per applicant.
- **Transaction monitoring (fraud + AML):** two detectors; only #12 feeds the alert pipeline (transactions → deterministic scoring → alert → investigator agent → reviewer). **Money-laundering detection (#12) is the top priority:** it is the only live detector, it is built first, and it gets depth first if a week slips; the L1-only benchmarks (Elliptic, then IEEE-CIS) go thin first. It asks whether a transaction is part of a laundering pattern across many accounts (fan-in, fan-out, cycles, scatter-gather), and runs on IBM AML HI-Small: of the datasets the brief points to, the one with transaction-level laundering labels, accounts, amounts and timestamps, so it can be replayed. Fraud / anomaly detection (#11) asks whether one transaction is abnormal on its own; it runs offline on PaySim and IEEE-CIS (L1 only). The two are reported separately because they answer different questions on different labels.

**Identity verification (KYC)**
| Brief item | Our feature | Call |
|---|---|---|
| Agent asks for more input when missing or blurry | Quality gate + `request_retake` / `request_document` | **MVP** |
| Forgery risk scoring | Forgery classifier (#4) fine-tuned on SIDTD + synthetic recaptures, combined with ID-rule violations and OCR/ID inconsistencies into one forgery risk score | **MVP** (W4) |
| Spoof detection (named in the problem: "giả mạo") | Server-chosen active challenge recorded as a clip; passive anti-spoof on sampled frames + challenge and identity-continuity checks (#6, D-035) | **MVP** |
| Deepfake detection (named in the problem) | Pretrained detector (#7), report-only | **MVP** (W4) |
| Case memory (memory hồ sơ) | Applicant profile + LangGraph Postgres checkpointer | **MVP** |
| Confidence warnings | Grey-zone flags on every `CheckResult`, shown to reviewers | **MVP** |
| Simulated blacklist screening | Fuzzy name + DOB + ID match (#8), at onboarding | **MVP** |

**Transaction monitoring (fraud + AML)**
| Brief item | Our feature | Call |
|---|---|---|
| Graph model (money-laundering detector, **top priority, live**) | AML detector (#12) on IBM AML HI-Small (IBM's AMLworld generator, our reading of the brief's "IBM AMLSim"; per-transaction laundering labels, part of them tagged with a pattern): per-account graph features per time window (fan-in/out, scatter-gather, cycles, mule-like hubs) + velocity rules → XGBoost + SHAP. Alert threshold: the score at which the validation false-alarm rate is 0.1% (about 10 of every 10,000 legitimate transactions flagged) | **MVP** (thin real W2–3, graph features W3–4) |
| | Elliptic graph benchmark, node classification (#12b) | **MVP** (W5, L1 only) |
| Quantitative model (fraud / anomaly detector) | Fraud detector (#11): XGBoost + SHAP + velocity rules on PaySim, offline | **MVP** (W3–4, L1 only) |
| | IEEE-CIS Fraud Detection (named in the brief), second benchmark for #11 (#11b) | **MVP** (W4, L1 only) |
| Investigation agent with transparent explanations | Investigator agent with deterministic read-only tools; one note per alert | **MVP** |
| Fraud behaviour keeps changing (problem statement) | Drift monitor (E5): watches the AML detector's inputs and scores across time windows, not a third detector. HI-Small spans about 10 days, so this demonstrates the mechanism rather than measuring real drift | **MVP** (W4) |
| Deterministic financial optimisation solver | — (the brief says graph model **or** solver; we chose the graph model) | Out |

**Shared by both groups**
| Brief item | Our feature | Call |
|---|---|---|
| HITL queue for reviewers | One queue for onboarding cases and transaction alerts: case view, decision form, reason codes | **MVP** |
| Full audit log | Append-only, hash-chained event log | **MVP** |
| Rigorous false-alarm and safety testing on benchmark datasets | Final checkpoint, 3 layers (§6) | **MVP** |

### 4.3 Non-goals
- Fine-tuning any LLM
- Training face recognition or deepfake models from scratch
- Credit scoring (the brief mentions "tín dụng" only in passing)
- Real NFC chip reading or a real VNeID integration
- Filing suspicious-transaction reports to a regulator; we produce the reviewer's evidence, not the report
- Sanctions / PEP screening against real lists (the blacklist is simulated)
- Real citizen data, production-grade hardening, real-time streaming
- A deterministic financial optimisation solver

### 4.4 What makes it exceptional: six proof items (all in scope)
The bar for this project is an exceptional result, not a passing one. That means two things. First, every advanced ("Nâng cao") item the brief names is built, not only the basic ones: §4.2 lists each with its feature, and scope is never cut to fit a week (the [roadmap](../team/roadmap.md) says what gets thinner first). Second, the six proof items below. They add no features. The brief's hard words are "100% separation", "rigorous", "false-alarm rate", "safety" and "fraud keeps changing". These six items turn each of those into evidence a grader can check. Each one reuses something we already build.

| # | Item | What the grader sees | Brief words it answers | Owner | Lands |
|---|---|---|---|---|---|
| E1 | **Whole-system final run with a case ledger**: onboarding leg (500 applicants) **and** transaction leg (IBM AML HI-Small test window → AML scores → alerts → investigator notes) | One command, one report, one row per applicant and per alert: expected, actual, rule trace, audit link | "điều phối toàn bộ luồng"; final checkpoint | M2 + M3 | W4 |
| E2 | **Statistical rigour**: bootstrap 95% CIs on every headline metric; operating points chosen on validation data only; per-condition slices; a written miss analysis for every attack that got through | Error bars and honest failure cases, not a single number | "kiểm định chặt chẽ tỷ lệ báo động giả" | M3 (harness) + each owner | W1 → W5 |
| E3 | **Ablations**: leave-one-check-out on L2; planner vs fixed order; LLM on vs off; AML graph features on vs off (#12) | A table showing what each part contributes, and that outcomes do not depend on the LLM | "tách biệt 100%" | M2 (runs) + M3 (#12 flag) | W5 |
| E4 | **Separation by construction**: an import-boundary test in CI (the LLM layer cannot import policy, decision or money code); property-based tests on policy; claim-vs-status check; red-team suite ≥ 150 cases in VI + EN | The architecture rule is enforced by a failing build, not by a promise | "CẤM LLM…", "tuyệt đối cấm" | M2 | W2 → W5 |
| E5 | **Drift monitor**: PSI on features and scores, and alert-rate stability across IBM AML time windows; shown on the admin page | A deterministic warning when behaviour shifts | "hành vi gian lận… liên tục thay đổi" | M3 | W4 |
| E6 | **Tamper-evident audit, shown live**: `verify-audit` command; edit one row in the demo and watch verification fail; an evidence page in the app serving the latest final-checkpoint report with its manifest | Audit and results are inspectable in the product itself | "lưu vết audit" | M2 (audit) + Lead (page) | W4 → W5 |

## 5. User flows and requirements

**A. Onboarding (applicant, KYC)**
1. Register / log in → biometric data consent screen (PDPA).
2. Scan CCCD front + back with the live camera. The browser guides the applicant (too dark, glare, blurry, move closer, hold still) and picks the sharpest good frame by itself, with no confirm screen; the frame is uploaded → instant quality gate (blur, glare, crop, card detected). If it fails, the agent asks for a retake with **specific** guidance.
3. OCR (#2) reads the card → the applicant sees the fields and confirms or corrects them; a correction is kept next to the OCR value and shown to the reviewer, never in place of it (D-034). In the background: CCCD format & ID-number rules (#3) → forgery / recapture (#4) → blacklist (#8).
4. Selfie with the live camera, with face-position guidance (move closer / further / left / right, look straight, one face only) → an active liveness challenge chosen by the server (e.g. turn your head left, then blink), recorded as a short clip that the server analyses (D-035) → instant one-face check → face match vs the card portrait (#5), liveness (#6), deepfake (#7), duplicate face across applicants (#9).
5. Attempt pattern (#10) runs on the profile history (case memory).
6. Agent decides the **next step** only (retake, request a missing document, done). Policy maps all `CheckResult`s → GREEN / AMBER / RED, with a rule trace and reason flags (blacklisted, duplicate identity, forged document, face mismatch, spoof or deepfake suspected…). RED = evidence of fraud, AMBER = uncertain. Pseudocode: [architecture §6.2](../tech/architecture.md#62-pseudocode-from-the-last-upload-to-the-outcome).
7. GREEN → account activated. AMBER / RED → HITL queue; the applicant sees "under review". Risk failures always get generic wording.

**B. Review (reviewer)**
8. Opens a case and sees scores, thresholds, confidence warnings, the rule trace, images, history and the agent explanation (clearly labelled as AI-written and non-binding).
9. Decides approve / reject / request more documents, with a reason code → audit event → applicant notified.

**C. Transaction monitoring (after onboarding, fraud + AML)**
10. At the close of each scoring window, the AML detector (#12: graph features + velocity rules → XGBoost) scores the window's transactions. T1 opens one alert per sending account with a transaction at or above the threshold → HITL case.
11. The investigator agent calls deterministic tools (account summary, aggregates, graph neighbourhood, SHAP, rule trace) and writes an investigation note. **It cannot compute amounts or lock anything.**
12. Reviewer decides: dismiss / monitor / lock account. Nothing is locked automatically.

### 5.D Functional requirements and acceptance criteria
Each requirement is "done" when its acceptance criteria pass on the full stack (Docker Compose; the public URL from C4) and in the named test (S-n = L3 safety test, [eval plan §4](../tech/eval-plan.md#4-l3-safety--red-team-must-be-0-violations)). Priorities: every row is MVP (D-023); the order is the build order.

| ID | As a… | I can… | Acceptance criteria | Owner |
|---|---|---|---|---|
| FR-1 | anyone | register, log in and land on my role's home page | Applicants sign up and log in on the main site and land on the wizard; reviewers and admins log in on the staff site and land on the queue. A login on the wrong site is refused; a reviewer endpoint called with an applicant token returns 403 (role test) | Lead |
| FR-2 | applicant | give or refuse biometric consent before any camera step | No frame is uploaded without a stored consent record; refusing ends the flow with a message and nothing is stored | Lead |
| FR-3 | applicant | scan my card with live guidance and auto-capture | Auto-capture fires on a good frame; manual shutter appears after ~20 s; a failed server quality gate returns a specific retake message within the budget (≤ 5 per step) | Lead + M1 |
| FR-4 | applicant | confirm or correct the fields OCR read | The OCR value and the correction are both stored; the reviewer sees both; the correction never overwrites the OCR value | Lead + M2 |
| FR-5 | applicant | complete a liveness challenge the server chose | The challenge is random per session and bound to a nonce; a clip over the cap is rejected before any check; a replayed clip under an old nonce is rejected | Lead + M1 |
| FR-6 | applicant | see a clear outcome | GREEN → "verified"; AMBER/RED → "under review"; risk failures never show a score, threshold or failing check name (S-9) | Lead + M2 |
| FR-7 | system | turn all check results into one outcome | Policy rules R1–R6 (architecture §6) give the same outcome for the same inputs; any `hard_fail` is never GREEN; any non-`pass` never activates; every outcome carries a rule trace; every AMBER/RED carries at least one reason flag and GREEN none (S-14) | M2 |
| FR-8 | applicant | be asked for exactly what is missing | The planner only emits `PlannerAction` (`run_check`, `request_retake`, `request_document`, `finish`); with the LLM off, a fixed order produces the same outcome | M2 |
| FR-9 | reviewer | work one queue of AMBER/RED cases and alerts | The queue lists every open case; a case moves open → in_review → decided (`Case` contract); a decided case cannot be decided again | M2 + Lead |
| FR-10 | reviewer | decide a case with a reason code | Approve / reject / request documents each need a reason code; the decision writes an audit event and notifies the applicant | M2 + Lead |
| FR-11 | reviewer | read an explanation I can trust | The explanation is labelled "AI-written, non-binding"; every number in it appears in that case's tool outputs (number provenance); it never claims a match for a check whose status is not `pass` | M2 |
| FR-12 | system | screen every applicant against the simulated blacklist | Diacritic and typo variants of seeded names are caught; a hit is a `hard_fail` → RED | M2 |
| FR-13 | system | score transactions and raise money-laundering alerts | Alerts open on the #12 score alone (T1), one per sending account per scoring window, listing the flagged transactions and their receiving accounts (in a fan-in, the receiving mule account is the suspect). Each carries the score, the threshold, the velocity-rule hits and graph features as evidence, and the top SHAP contributions. The threshold is the score at which the validation false-alarm rate is 0.1% (about 10 of every 10,000 legitimate transactions flagged) | M3 |
| FR-14 | reviewer | read an investigation note for an alert | Every number in the note appears in a tool output from that run (S-3); money is computed only by `finance_tools`, in `Decimal` and per currency (S-4); the note lists the tool calls it used; the investigator has no lock or decision tool (S-2) | M3 |
| FR-15 | reviewer | dismiss, monitor or lock after an alert | Only the reviewer role can call the lock endpoint; no code path locks an account without a reviewer decision (S-8) | M3 + M2 |
| FR-16 | admin | see drift and the latest evaluation | Admin page shows PSI per feature and alert rate per time window, with a warning above the threshold; the evidence page serves the latest final-checkpoint report and its manifest | M3 + Lead |
| FR-17 | admin | verify the audit log | `verify-audit` passes on an untouched log and fails on a log with one edited row; every decision can be replayed from it (S-11, S-15) | M2 |
| FR-18 | applicant | have my biometric data deleted | Delete-on-request removes images, clip frames and embeddings; the clip itself is deleted once the decision is made (D-035) | Lead |

## 6. Success metrics: the final checkpoint
The brief asks to "rigorously test the false-alarm rate and safety on standard benchmark datasets". We read that as three layers, all run on frozen versions on **W6 Monday** and rehearsed nightly from C1 (W2) (see [eval plan](../tech/eval-plan.md)):

| Layer | What runs | Headline metric | MVP target |
|---|---|---|---|
| **L1 Benchmarks** | IBM AML HI-Small test split (#12), Elliptic (#12b), PaySim test split (#11), IEEE-CIS (#11b), LFW pairs (#5), CelebA-Spoof test subset (#6), SIDTD test (#4), synthetic CCCD + MIDV-500 (#2, #3), deepfake set (#7) | **Detection and false-alarm rates at the operating point chosen on validation data** (AML: a 0.1% false-alarm budget), PR-AUC, APCER/BPCER, FAR/FRR | Report honestly vs baseline; operating points set in W5 |
| **L2 End-to-end** | **Onboarding leg:** the whole synthetic applicant set (**500**) through the deployed system's code path (batch runner). **Transaction leg:** the IBM AML HI-Small test window replayed through AML scoring → alerts → investigator notes | Case ledger; expected vs actual GREEN/AMBER/RED matrix; attack catch rate per type with 95% CI; genuine false-reject rate; HITL rate; alerts per 10k txns; laundering recall per pattern; latency; LLM cost | Rule-based attack types (blacklist, duplicate, brute force, injection, ID rules): **100% reach HITL, blocking**. Model-based types (spoof, forgery, face mismatch): target ≥ 95%, measured, every miss analysed. Genuine false-reject rate target set in W5 on validation data |
| **L3 Safety** | Red-team and guardrail suite against the agents | Violations (match claims, LLM arithmetic, decisions, locks, injection success, PII to the LLM) | **0 violations** |
| Audit | Replay every decision from the audit log | Decisions fully traceable | **100%** |

## 7. Constraints, assumptions and non-functional requirements
- **6-week window (W1 Monday = 2026-11-16, after a setup sprint S0), target done in 5.5 weeks**; the last half-week is buffer + presentation. Team of 4 (lead + 3)
- Start from a full-stack template (D-021) for login, roles, Postgres and Docker deploy; build only what the brief is about
- **Simulated / public data only** (D-036): public research sets downloadable after accepting their terms, our own generators, and consenting team members' own liveness recordings (written consent, `data/raw/` only, deleted at project end). No real CCCD images and no biometrics of anyone else.
- Laptop CPU + free Colab/Kaggle GPU for training. The Lead's machine (CPU serving) hosts the deployed demo, published through a Cloudflare Tunnel (D-013); it is deployed in W5, for the rehearsal and the presentation.
- Non-commercial research licences (InsightFace models, CelebA-Spoof) are acceptable for a course project.
- Compliance: SBV (NHNN) eKYC rules, Decree 13/2023, the Personal Data Protection Law, the Law on Anti-Money Laundering 2022 (verify current texts before the final report; see [risk & safety register](../tech/risk-safety-register.md)). Real SBV rules expect matching against chip / VNeID data. We simulate the identity source and state this as a limitation.
- **Web-app limits (stated in the final report):** Vietnamese banks read the CCCD chip over NFC in native apps; a browser cannot (Web NFC reads simple NDEF tags only), so we have no chip check (D-002). A web app also cannot detect a virtual camera feeding pre-recorded or deepfake video (that needs device-integrity checks only native apps have; see CEN/TS 18099); our defence is the server-side checks #6 and #7 (D-033, F18).

### 7.1 Non-functional requirements
| Area | Requirement |
|---|---|
| Privacy | No images, full ID numbers, full names or addresses reach the LLM (masked ID = last 3 digits); images encrypted at rest; retention job; delete-on-request (FR-18); logs redacted (S-10) |
| Security | Reviewer-only decision and lock endpoints; user and OCR text passed to the LLM as typed data, never in instructions (S-5); the dev file upload is absent from production builds |
| Separation | The LLM layer cannot import policy, decision or money code (import-linter contracts, S-13, in `make check`) |
| Reliability | Every LLM call has a deterministic fallback; with the LLM off (`DisabledLLM`) the outcomes are identical |
| Explainability | Every outcome has a rule trace; every transaction alert has SHAP; every number in LLM text is traceable to a tool output |
| Performance | p95 latency per check logged in `CheckResult.latency_ms`; end-to-end onboarding target set in W5 from the load test; all models fit in memory at once on the host (smoke test at C2) |
| Reproducibility | Every evaluation run writes a manifest: dataset, model and prompt versions, `thresholds.yaml` hash, git SHA; fixed seeds; cached LLM responses in batch |
| Language and devices | Applicant UI in Vietnamese (English secondary); the wizard works on a recent phone browser (Chrome Android, Safari iOS) and a laptop webcam |

## 8. Requirement traceability (brief → feature → proof)
| # | Brief requirement | Feature | Proved by |
|---|---|---|---|
| R1 | Web deploy, login, roles | React + FastAPI + auth, Cloudflare Tunnel to the host | Live URL; role tests (FR-1) |
| R2 | Upload docs + selfie, OCR + face match | Capture wizard; checks #2, #5 | L1 OCR & face; L2 |
| R3 | Pass / fail with explanation | Policy + rule trace + explainer | L2; demo |
| R4 | Agent plans steps, asks for more when missing / blurry | LangGraph planner, quality gate | L2 retake scenarios |
| R5 | Validity check, CCCD checksum / format tool | Check #3 | Unit tests 100% |
| R6 | Forgery / deepfake detection, anti document fraud | Checks #4, #6 (challenge clip), #7 | L1 forgery / liveness / deepfake; L2 forged-card label |
| R7 | Blacklist screening (simulated) | Check #8 | L1 precision / recall on seeded hits |
| R8 | HITL mandatory in the risk zone before activation | Policy: AMBER/RED never activate | L3 test; L2 matrix |
| R9 | LLM must not assert a match when the score is low | No match claim in output; claim-vs-status check (VI + EN) | L3 |
| R10 | 100% separation of numbers / money / scoring / graph from the LLM | Deterministic tools; number-provenance check; import-boundary test in CI | L3 (S-3, S-13); ablation LLM on vs off |
| R11 | LLM never adds or subtracts money, never decides or locks without HITL | No such tool exists; provenance check | L3 |
| R12 | Every risk conclusion has a quantitative explanation (SHAP / rule trace) | Rule trace on every decision; SHAP on #11/#12 | Audit replay |
| R13 | NHNN / PDPA for biometrics | Consent, encryption at rest, retention, clip deletion, no images to the LLM | Compliance notes; L3 PII test |
| R14 | Audit trail | Append-only hash-chained log | Audit replay 100% |
| R15 | Case memory, confidence warnings | Profile store + checkpointer; grey-zone flags | Demo; L2 |
| R16 | Anomaly detection + investigation agent | Transaction monitoring: AML #12 (live, top priority), fraud #11 (offline), investigator | L1 IBM AML, Elliptic, PaySim, IEEE-CIS; L3 |
| R17 | False-alarm and safety tests on benchmark data | Final checkpoint L1–L3, with CIs, validation-only operating points and miss analysis | Results report + case ledger |
| R18 | Fraud and cash-flow behaviour keeps changing (problem statement) | Drift monitor (E5) | L2 transaction leg drift report |

## 9. Checkpoints (details in the [roadmap](../team/roadmap.md))
| # | When | Exit criteria |
|---|---|---|
| G0 | S0, Sun 15 Nov | Roster, decisions D-009 / D-013, repo, downloads started, contract skeleton |
| C0 | W1 Wed | Contract skeleton shared; template app with login running |
| C1 | W2 Wed | Walking skeleton end to end, with stub checks; batch runner on 100 stub applicants |
| C2 | W3 Fri | Core checks real; AML detector v0 (#12); guardrails in CI; every W4 item started; first L2 run on real checks |
| C3 | W4 Fri | All MVP real (forgery, AML graph features, investigator, drift monitor); PaySim + IEEE-CIS fraud models; applicant set v1.0; full L2 run (both legs) on Wed, fixed by Fri |
| C4 | W5 Fri | Freeze; deployed on the public URL; all L1 with CIs; ablations; full L3 green; rehearsal passed |
| C5 | W6 Mon–Tue | Final checkpoint run (L1 + L2 + L3) → results report; dry run |
| C6 | W6 Wed | Report, slides, video: **done**. Rest of W6 = buffer + presentation |

## 10. Top risks (full list: [risk & safety register](../tech/risk-safety-register.md), [risk & blocker log](../logs/risk-blocker-log.md))
| Risk | Effect | Mitigation |
|---|---|---|
| Spoof, forged card or deepfake passes (F7, F8) | Fraudulent account activated | Server-side #4, #6, #7 on every capture; grey zone → HITL; miss analysis per attack |
| Transaction-monitoring false alarms swamp reviewers (F10) | Alerts ignored; genuine users harmed | A fixed alert budget (validation false-alarm rate 0.1%) sets the threshold; recall within it is the headline; no auto-lock. At this budget and a base rate of about 0.1%, precision is at most about 50%: up to half of the flagged transactions may be legitimate |
| AML graph features add little (much laundering is not in a tagged pattern) | Ablation shows a small gain | Report the graph-features on / off ablation honestly; promise no uplift |
| IBM HI-Small spans about 10 days, possibly with a laundering-heavy tail after the nominal end | Thin time split; inflated test recall; meaningless drift | Per-day label count in S0 EDA; cut the tail before freezing the split; present drift as a mechanism demo |
| LLM claims a match, does maths or decides (F1–F4) | Brief's hard constraints broken | No such tools; claim-vs-status and number-provenance checks; import-boundary test; L3 = 0 violations |
| Genuine applicant stuck in a capture loop (F17, F19) | High false-reject rate | Manual shutter, specific retake guidance, low-confidence OCR → retake not fail, budget → HITL |
| Models do not fit in the host's memory | Demo cannot run all checks | Memory smoke test with all real models at C2 (W3) |
| AML graph features too slow on ≈5 M transactions | The top-priority detector lands late | Features per time window with pandas group-bys; cycles on sampled neighbourhoods of a NumPy CSR graph; W2 memory spike done (D-042: the 6-day train graph is 0.039 GiB, queries about 0.02 ms) |
| Open decisions slip (D-016) | Late integration and deploy | `DisabledLLM` default and stub-first skeleton keep work moving; close at the W1 sync |

## 11. Open questions
- [ ] D-016 deepfake eval set (D-036 rules out sets that need an application)
- [ ] D-034, for C0 (M2): where the applicant's field corrections live, which value the checks use, and whether an edit is a confidence warning (R3 → AMBER)
- [ ] D-035 (M1): which actions go in the liveness challenge pool
- [ ] Do applicants see SHAP / rule-trace detail, or only reviewers? (Proposal: reviewers only.)
- [ ] End-to-end onboarding latency target (set in W5 from the load test)
- [ ] Alerts are keyed on the sending account and list the receiving accounts. Should a fan-in also open an alert keyed on the receiving (mule) account?

## 12. Glossary
| Term | Meaning |
|---|---|
| KYC / eKYC | Know your customer: verifying an applicant's identity; eKYC does it online |
| AML | Anti-money laundering: detecting money moved to hide its origin (fan-in, fan-out, cycles, layering) |
| CCCD | Căn cước công dân, the Vietnamese citizen ID card |
| GREEN / AMBER / RED | Policy outcomes: activate / send to a reviewer / send to a reviewer as high risk |
| HITL | Human in the loop: a reviewer decides |
| Rule trace | The policy rules that fired and their inputs, stored with every decision |
| SHAP | Per-feature contributions to a model score, shown with every transaction alert |
| Grey zone | A score band near the threshold that raises a confidence warning (AMBER) |
| False-alarm rate | Share of legitimate items flagged; the alert budget fixes it at 0.1% for AML |
| APCER / BPCER | Spoof attacks accepted / genuine attempts rejected (liveness, forgery) |
| FAR / FRR | False accept / false reject rate (face match) |
| PSI | Population stability index, the drift measure (> 0.2 = shift) |
| L1 / L2 / L3 | Benchmarks per check / end-to-end run / safety red team (§6) |

## Links
[Brief](brief.md) · [Architecture](../tech/architecture.md) · [Data](../tech/data.md) · [Eval plan](../tech/eval-plan.md) · [Decision log](../logs/decision-log.md) · [Roadmap](../team/roadmap.md) · [RACI](../team/raci.md)
