# Architecture overview

> Owner: Nguyễn Ngọc Quang · Last updated: 2026-11-13 · Status: **Draft v1** (from the [brief](../product/brief.md))
> Stack follows the brief's suggestions unless a decision in the [decision log](../logs/decision-log.md) says otherwise.

## 1. System context
LLMs sit on the **control and explanation path only**. Every number comes from a deterministic component, and every decision comes from the policy or a reviewer.

The system diagram is in [architecture_diagram.md](../architecture_diagram.md#sơ-đồ-hệ-thống).

## 2. Components
> **Paths in the repo:** the domain paths below are subpackages of one Python package, `backend/ekyc/` (so `policy/` is `backend/ekyc/policy/`). `web/` is `frontend/`, `api/` is `backend/app/` (from the template), and `eval/`, `data/`, `deploy/` are at the repo root. `backend/ekyc/service/` (`onboarding.py`, `monitoring.py`) is the service layer that the API and the batch runner both call. It injects checks and tools into the agent and runs the policy **after** the graph, so the agent package never imports policy code.

| Component | Responsibility | Tech | Owner | Path |
|---|---|---|---|---|
| Contracts | Pydantic schemas (§5): the only thing modules share | pydantic v2 | Lead (final say); drafts: M2 | `contracts/` |
| Web | Applicant capture wizard (live camera, on-device guidance hints, auto-capture; D-033), reviewer console, admin | React + Vite + TypeScript; MediaPipe Tasks Vision (selfie hints) | Lead | `web/` |
| API & auth | Routes, JWT sessions, roles (applicant / reviewer, the one staff role), every staff endpoint behind `ReviewerUser` (D-037) | FastAPI | M2 (routes, DB models); Lead (auth / roles) | `api/` |
| Storage | Postgres tables, pgvector, encrypted image & field store (AES-256-GCM + HKDF-SHA256 subkeys derived from `IMAGE_STORE_KEY` on local volume / secret manager) | PostgreSQL 18 + pgvector, encrypted local-volume image store | Lead | `storage/` |
| Onboarding agent | LangGraph graph, planner + explainer nodes, Postgres checkpointer (= case memory) | LangGraph, Gemini adapter or DisabledLLM (default); deployment model `gemini-3.1-flash-lite` (D-009) | M2 | `agent/onboarding/` |
| Investigator agent | Structured alert notes from read-only tools, with an optional AI summary | Python | M3 | `agent/investigator/` |
| Reviewer assistant | Answers AML alert, rule, glossary, and legal questions using twelve read-only tools and a `decline` control tool (D-054–D-057). Knowledge comes from code-derived rules, a curated AML and banking glossary, and the official legal tree navigated by outline and lexical search. Legal citations link to the staff law reader and to the provision’s official PDF page. Clear unsafe inputs are blocked before the model. Tool results sent to the model are sanitized. The loop limits steps and calls, and checks both model and fallback prose for numerical grounding, PII, and D-008 wording. The API builds UI blocks and citations from validated tool results and saves the turn (redacted question and answer, blocks, citations, follow-ups, stop reason; no tool outputs) through `once()` after the turn runs (system rules 3 and 4). Conversations persist per reviewer until deleted and reopen by URL (`/assistant?id=`), with an LLM title checked by the output guardrail (D-055) | Python, `LLMClient.step()`, deterministic fallback | M1 (assistant, route), M3 (tools) | `agent/assistant/`, `app/chatbot/`, `app/api/routes/chat.py` |
| Guardrails | Output schema, claim-vs-status check (VI + EN), number provenance, tool allow-list, import-boundary test | Python | M2 | `agent/guardrails/` |
| Checks A: Document | Quality gate, OCR, CCCD rules, forgery / recapture | OpenCV, PaddleOCR + VietOCR, Tesseract (baseline), EfficientNet / MobileNet, rapidfuzz | M1 | `checks/document/` |
| Checks B: Person | Face match, liveness, deepfake, duplicate face | InsightFace (SCRFD + ArcFace), LIVE-1/r02 (EfficientNet-B0), MiniFASNetV2 (L1 baseline), CommunityForensics ViT, onnxruntime, pgvector | M1 | `checks/person/` |
| Blacklist #8 | Simulated list, normalised name with a one-edit typo rule; exact DOB and listed ID | Python | M2 | `checks/blacklist/` |
| Check: Attempts | Retry / attempt pattern over the profile history | Rules | M2 | `checks/attempts/` |
| AML detector | #12, the live transaction model and the top priority: per-account graph features per time window on IBM AML HI-Small (fan-in/out, scatter-gather, cycles, hubs) + velocity rules (`rules.py`) → XGBoost + SHAP; Elliptic benchmark #12b. Features are computed per time window with pandas group-bys; cycles and neighbourhoods on a NumPy CSR account graph with capped, seeded neighbour samples (D-042: the 6-day train graph is 0.039 GiB) | pandas, NumPy, XGBoost | M3 | `risk/aml/` |
| Fraud detector | #11, offline (L1 only): PaySim pipeline, XGBoost + SHAP, the velocity rules from `risk/aml/rules.py` that apply; IEEE-CIS benchmark #11b | XGBoost, SHAP, pandas | M3 | `risk/txn/` |
| Drift monitor | PSI on features and scores, alert rate per time window (E5) | pandas | M3 | `risk/drift/` |
| Transaction replay | Replays a transaction window in time order through scoring → alerts (demo and L2 transaction leg) | Python | M3 | `risk/replay/` |
| Finance tools | Exact arithmetic on money (Decimal), aggregates, account summaries | Python `Decimal`, SQL | M3 | `risk/tools/` |
| Policy | Deterministic rules + `thresholds.yaml` → outcome + rule trace | Python | M2 | `policy/` |
| HITL | Queue, case lifecycle, reviewer decisions, reason codes | FastAPI + React | M2 (API); Lead (screens) | `hitl/` |
| Audit | Append-only, hash-chained events; replay script | Postgres | M2 | `audit/` |
| Eval | Benchmark scripts (L1, one per benchmark in `eval/l1/`), batch runner (L2), red-team suite (L3), report generator | pytest, pandas | M2 (L2 runner, L3, report); M3 (L1 harness); each owner (L1 rows) | `eval/` |
| Deploy | Docker Compose on AWS r6g.large behind a Cloudflare Tunnel (D-059), CI, from the template (D-021) | Docker, cloudflared, GitHub Actions | Lead | `deploy/` |

## 3. Onboarding graph (LangGraph)
The graph is drawn in [architecture_diagram.md](../architecture_diagram.md#luồng-mở-tài-khoản-langgraph).

- **The card steps receive the stills the wizard captured from the live camera** (D-033). **The face step receives the recorded challenge clip and one still grabbed from inside the recording** (D-035); the server picks the frames it analyses and keeps the still plus at most 4 audit frames. After the still, the screen plays a random colour sequence the server drew, and the recording continues through it (D-045). The browser's live hints help the applicant frame the shot; they are not checks and never reach the graph or the policy.
- **Server admission per card capture (D-043).** The upload and demo card routes run #14 generic capture quality, #13 document type/side, then #1 supported-card quality only for a supported result. Clear unsupported and uncertain documents skip ID-specific quality. The wizard advances only on `ready`; retake, unsupported replacement, uncertain/manual review and technical outage are distinct. Retakes are explicit and bounded; idempotency replays do not spend attempts. Browser guidance is advisory.
- **Server gates on every onboarding run.** The service independently enforces #1 → #13 → remaining checks. A non-pass gate ends execution before OCR, forgery or biometrics; policy receives the partial results. On admission, OCR, forgery and the person checks run in prerequisite waves; #3/#8/#9 wait for OCR, and #10 runs last. One final result per check is recorded. Risk results feed policy and never give diagnostic feedback to the applicant.
- **Planner and fallback.** The planner orders a schema-validated plan containing every required check once, then finishes after the join. It cannot change the deterministic admission prerequisites or grant activation. DisabledLLM uses the same fixed plan and produces the same outcomes (B3). Recovery requests come from policy. Missing required results are `CHECK_MISSING` → AMBER.
- **Case memory:** the LangGraph checkpointer persists graph state per applicant. The `ApplicantProfile` table keeps prior sessions, attempts and decisions across sessions.

## 4. Checks
| # | Group | Check | Method | Train / reuse | Benchmark (L1) | MVP |
|---|---|---|---|---|---|---|
| 1 | A | Quality gate (blur, glare, crop, card present) | OpenCV metrics + card detector | Code / reuse | Synthetic augmented set | Yes |
| 2 | A | OCR fields | PaddleOCR (detect) + VietOCR (recognise); Tesseract `vie` as baseline | Reuse | Synthetic CCCD; MIDV-500 (Latin fields) | Yes |
| 3 | A | CCCD format & ID-number rules (§4.1) | Rules | Code | Unit cases | Yes |
| 4 | A | Document forgery / recapture | EfficientNet-B0 or MobileNetV3 classifier | **Fine-tune** on SIDTD + synthetic recaptures | SIDTD test split | Yes |
| 5 | B | Face match: card portrait vs selfie | InsightFace ArcFace embeddings + cosine | Reuse, tune threshold | LFW pairs + synthetic pairs | Yes |
| 6 | B | Liveness / anti-spoof: passive on frames sampled from the recorded clip, aggregated + active challenge and identity continuity verified on the clip (D-035) + the face's reflection of a server-drawn colour sequence (D-045) | LIVE-1/r02 (EfficientNet-B0; MiniFASNetV2 is the L1 baseline); head pose from the five face landmarks; ArcFace for identity continuity; face-skin chromaticity cross-correlated with the flashed colours | Reuse + code | CelebA-Spoof test subset (passive part); team members' consented live, print and screen-replay clips (flash part, D-036) | Yes |
| 7 | B | Deepfake / synthetic face | CommunityForensics ViT-S, an AI-generated-image detector (MIT) | Reuse | Small public set (D-016) | Yes, report-only |
| 8 | A | Blacklist (simulated) | rapidfuzz on normalised name + DOB + ID | Code | Seeded hits incl. diacritic / typo variants | Yes |
| 9 | B | Duplicate face across applicants | pgvector nearest neighbour on face embeddings | Code | Synthetic duplicates | Yes |
| 10 | — | Attempt pattern | Rules on profile history | Code | Scenario cases | Yes |
| 11 | D | Fraud / transaction anomaly (offline, L1 only) | XGBoost + SHAP + velocity rules | **Train** | PaySim test split; IEEE-CIS | Yes |
| 13 | A | Document type and side | DOC-1 EfficientNet-B0; low confidence abstains | Fine-tune on our watermarked specimen layout + public mock negatives | Group-disjoint validation; frozen r03 tested, see document admission | Yes |
| 14 | A | Generic capture quality | Contrast, focus, noise, clipped glyphs and detail-obscuring glare; no supported-ID shape requirement | Code | Reference-audited synthetic/public-mock development and fresh holdout | Yes |
| 12 | D | Money laundering (AML): the live transaction detector, top priority | Graph features (pandas, NumPy CSR graph) + velocity rules → XGBoost + SHAP | **Train** | IBM AML HI-Small; Elliptic | Yes |

### 4.1 CCCD ID-number rules (check #3)
The 12-digit number has **no official checksum**. We validate its structure (Circular 59/2021/TT-BCA, **verify against the original text**):
- Digits 1–3: province code of birth registration (001–096, from the official list)
- Digit 4: century + sex: 0 = male / 1 = female for 1900–1999; 2 = male / 3 = female for 2000–2099
- Digits 5–6: last two digits of the birth year
- Digits 7–12: random

Cross-field rules: the ID number agrees with the OCR'd DOB and sex; dates are valid; the card has not expired on the day it was captured (`CheckInput.as_of`, never the clock, so a rerun gives the same result); the expiry date matches the age milestones (to verify); the applicant meets the minimum age (config); names contain only valid Vietnamese characters. A contradiction between fields is `hard_fail`; an expired card on its own is `fail` (AMBER: usually an applicant who has not renewed, not fraud); a field that is missing or unreadable is `error`.

## 5. Contracts (the skeleton; owners fill them in as they build)
```python
class CheckResult(BaseModel):
    check: str                 # "face_match"
    score: float | None        # raw score from the model or rule
    direction: Literal["higher_is_safer", "higher_is_riskier"]
    threshold: float | None
    grey_zone: tuple[float, float] | None   # confidence-warning band, from thresholds.yaml
    status: Literal["pass", "grey", "fail", "hard_fail", "error"]
    reasons: list[str]          # machine codes, e.g. "FACE_SCORE_BELOW_THRESHOLD"
    evidence: dict              # references (image ids, matched blacklist row) – never raw images
    model_version: str
    latency_ms: int

class Decision(BaseModel):     # produced ONLY by policy/ or a reviewer
    case_id: str
    outcome: Literal["GREEN", "AMBER", "RED"]
    label: str                 # computed from rule_trace, never passed in or stored: short reason for the colour, reviewer-only
    decided_by: Literal["policy", "reviewer"]
    rule_trace: list[RuleHit]   # e.g. RuleHit(rule="R3", inputs={"face_match": 0.41}, effect="AMBER", flag="FACE_MISMATCH")
    flags: list[Flag]           # why AMBER / RED (§6.1), RED reasons first; empty exactly when GREEN
    policy_version: str

class PlannerAction(BaseModel):  # one step; the planner LLM outputs only a PlannerPlan of these
    action: Literal["run_check", "request_retake", "request_document", "finish"]
    target: str
    user_message_key: str       # pick from approved deterministic message templates

class PlannerPlan(BaseModel):   # every check it starts now, or one finish
    actions: list[PlannerAction]
```
Also in the skeleton: `ApplicantProfile`, `Case` (HITL lifecycle: open → in_review → decided), `AuditEvent` (prev_hash, hash, actor, type, payload_ref), `Alert`, and every tool's input/output schema.

An `InvestigationNote` (D-062) carries typed account facts, exact totals per original currency,
related account IDs, model reasons and velocity hits. The read-only tools build all the
evidence at the alert's data-day cutoff. The investigator may add a guarded Vietnamese summary.
Cases return the structured notes and the staff UI identifies the AI-written summary.

## 6. Policy (v2, deterministic)
| Rule | Condition | Outcome |
|---|---|---|
| Q1 / D1 | Unusable capture, wrong side, unsupported document or uncertain classification; retry budget remains | Specific retake / supported replacement / uncertain recovery, never a fraud verdict |
| D2 | Applicant explicitly requests human review | AMBER, never automatic activation; hard failures still RED |
| R1 | Any `hard_fail`: blacklist hit, duplicate face with a different ID, forgery score ≥ hard threshold, ID-number rule violation | **RED** → HITL |
| R2 | Any `fail` on face match or liveness after the retake budget | **RED** → HITL |
| R2b | Deepfake #7 is **report-only**: a high deepfake score adds a confidence warning | **AMBER** → HITL (never RED on its own) |
| R1b | The card's fields may be misread: an ID-number or cross-field rule fails **and** the OCR confidence of a field it used is below the field threshold, or #3 could not read a field at all while OCR ran (an OCR `error` is an outage and goes to review) | `request_retake`, not a hard fail. Counts against the quality budget: policy takes `card_retakes` and, at `quality_per_step`, the hits stand, so no input retakes forever. Once the fields are read with confidence, R1 applies |
| R3 | Any `grey` status (confidence warning) | **AMBER** → HITL |
| R4 | Retry budget exhausted, or attempt pattern flagged | **AMBER** → HITL (RED if combined with R1/R2) |
| R5 | All checks `pass` | **GREEN** → activate |
| R6 | Anything else: a `fail` or `error` not covered above, or a required check missing | **AMBER** → HITL (so nothing uncovered can reach GREEN) |
| T1 | AML score (#12) ≥ its threshold (`checks.aml`: the score at validation false-alarm rate 0.1%), or a #12 error / non-finite score (`CHECK_ERROR`); one alert per sending account per scoring window, listing the receiving accounts. Velocity-rule hits are #12 features and evidence on the alert, not a trigger | Alert → HITL. **Never auto-lock.** |

Retry budgets (`thresholds.yaml`): quality ≤ 5 per step with specific guidance; face / liveness ≤ 2 retakes; hard fail = no retry; across sessions ≤ 5 attempts per ID number per 24 h.

**Three outcomes, on purpose.** GREEN is the only outcome that activates an account. AMBER and RED both go to a reviewer, but they tell the reviewer different things: RED = **evidence of fraud** (confirm and reject), AMBER = **uncertain** (look and decide). Folding AMBER into GREEN would activate borderline cases without a human (the brief forbids it); folding it into RED would label genuine applicants with a dim selfie as fraud and hide real fraud in the noise.

### 6.1 Reason flags
Policy sets one flag per rule hit, from the check that fired it (a check that hard-fails is RED under R1 whatever its flag). `Decision.flags` lists each flag once, so several errors show as one `CHECK_ERROR`; the rule trace keeps each one. `evaluate` rejects any check that is not an onboarding check. The reviewer sees the flags with the rule trace; the applicant never does (anti-probing, F6). Code: `ekyc/contracts/decision.py` (`Flag`), `ekyc/policy/engine.py`.

| Flag | From | Typical effect |
|---|---|---|
| `BLACKLISTED` | #8 blacklist | RED (R1) |
| `DUPLICATE_IDENTITY` | #9 same face under another ID | RED (R1); AMBER if grey |
| `FORGED_DOCUMENT` | #4 forgery / recapture | RED (R1); AMBER if grey |
| `ID_RULE_VIOLATION` | #3 CCCD rules | RED (R1) on hard_fail; AMBER (R6) on fail (an expired card); a retake under R1b when OCR is grey or a field is unreadable, `card_retakes` is under the quality budget and nothing else is RED |
| `FACE_MISMATCH` | #5 face match | RED after the retakes (R2); AMBER if grey |
| `SPOOF_SUSPECTED` | #6 liveness | RED after the retakes (R2); AMBER if grey (including a weak flash response, D-045) |
| `DEEPFAKE_SUSPECTED` | #7 deepfake | AMBER only (R2b) |
| `SUSPICIOUS_ATTEMPTS` | #10 attempt pattern | AMBER (R4) |
| `RETRY_EXHAUSTED` | #14 capture quality or #1 supported-card quality, budget used up | AMBER (R4); RED (R1) on hard_fail |
| `OCR_UNCERTAIN` | #2 OCR | AMBER (R3, R6); RED (R1) on hard_fail |
| `CHECK_ERROR` | any check returning `error` (under R2b, R4 or R6), and a #12 error or non-finite score in T1 | AMBER; T1: alert |
| `CHECK_MISSING` | a required check that never ran | AMBER (R6) |
| `DOCUMENT_UNSUPPORTED` | #13 confidently another document family, recovery exhausted | AMBER, never fraud by itself |
| `DOCUMENT_UNCERTAIN` | #13 abstains or wrong side remains unresolved | AMBER |
| `REVIEW_REQUESTED` | explicit applicant request | AMBER; existing RED wins |

### 6.2 Pseudocode: from the last upload to the outcome
The upload admission and the submitted-session checks both run on the server. Only the steps marked LLM call a language model, and none of them sets a number, a flag or the outcome.

```text
on card_uploaded(capture):
    capture_quality = run_capture_quality(capture)
    document = run_document_type(capture) only if capture_quality passed
    quality = run_supported_quality(capture) only if document passed
    persist admission inside once(); count consecutive recoverable failures per owner/side
    return ready | retake | unsupported | uncertain | unavailable | review

on session_submitted(case):
    # A partial card submission with review_requested is allowed; never auto-activates.
    plan = planner(required_checks)                # LLM or fixed fallback
    run capture_quality, document_type, quality_gate # deterministic prerequisites
    if all three passed: run remaining checks in prerequisite waves
    verdict = policy(results, card_retakes, review_requested)
    audit.append(results, verdict)
    if verdict is DocumentRequest:
        persist verdict.kind and prewritten hint; increment card_retakes
        request recapture, supported replacement or offer human review; return

    if verdict.outcome == GREEN:
        activate(case)                             # the only automatic activation
        show_applicant("verified")
    else:                                          # AMBER or RED
        hitl.open_case(case, verdict.outcome, verdict.flags, verdict.rule_trace)
        show_applicant("under review")             # same words for AMBER and RED (F6)
    commit(results, verdict, case)                  # release the onboarding transaction first

    if verdict.outcome in {AMBER, RED}:
        text = explainer(results, verdict)          # no DB transaction: guarded LLM text only
               or template(results, verdict)
        short_transaction(hitl.save_summary(case, text))

policy.evaluate(results, card_retakes, review_requested):            # architecture §6, ekyc/policy/engine.py
    if any check in results is not an onboarding check (#1-#10, #13, #14): raise error
    hits = []
    for r in results (sorted by check name):       # order never changes the outcome (S-14)
        if r.status == pass: skip
        flag = CHECK_ERROR if r.status == error else FLAG_BY_CHECK[r.check]   # one per check
        if r.check == deepfake:                 hits += (R2b, AMBER, flag)
        elif r.status == hard_fail:             hits += (R1,  RED,   flag)
        elif r.status == fail and r.check in {face_match, liveness}:
                                                hits += (R2,  RED,   flag)
        elif r.check in {attempt_pattern, capture_quality, quality_gate}:
                                                hits += (R4,  AMBER, flag)
        elif r.status == grey:                  hits += (R3,  AMBER, flag)
        else:                                   hits += (R6,  AMBER, flag)
    for c in required_checks missing from results:
        hits += (R6, AMBER, CHECK_MISSING)
    if not review_requested and card_retakes < quality_per_step and no RED hit:
        if capture_quality is fail or grey:
            return DocumentRequest(kind=retake, trace=[Q1, specific quality hint])
        if capture_quality is not error and document_type in {fail, grey}:
            return DocumentRequest(kind=unsupported | uncertain | retake, trace=[D1])
        if capture_quality is not error and document_type is pass and quality_gate in {fail, grey}:
            return DocumentRequest(kind=retake, trace=[Q1, specific quality hint])
    if review_requested:
        hits += (D2, AMBER, REVIEW_REQUESTED)
    others = hits without the cccd_rules hit
    if not review_requested and card_retakes < quality_per_step and no RED hit in others and
       (cccd_rules failed and ocr is grey  or  cccd_rules could not read a field and ocr ran):
        return DocumentRequest(trace = [R1b] + others)  # R1b; otherwise the cccd_rules hit stays
    if no hits:
        hits = [(R5, GREEN)]
    outcome = RED if any RED else AMBER if any AMBER else GREEN
    flags   = unique(flags of RED hits, then of AMBER hits)    # empty exactly when GREEN
    return Decision(outcome, flags, rule_trace = hits, decided_by = policy)
```

## 7. Safety mechanisms (enforcing the brief)
| Brief constraint | Mechanism |
|---|---|
| The LLM must not assert a match when the score is low | The onboarding explainer accepts structured selections only. The **claim-vs-status check** requires the exact status for the named check and requires every non-passing result to be represented. The server renders the resulting staff-only summary from fixed Vietnamese labels and statuses. The applicant never sees the summary. |
| No ungrounded LLM numbers | The onboarding **number-provenance check** compares a quote with the named score or threshold of that same check after normalizing decimal and grouping separators and applicable percentages. The server renders the original values. The investigator checks every number in its optional summary against the typed evidence and tool results. |
| Decisions come only from deterministic code or a reviewer | Live capture hints in the browser (D-033) are guidance only: they produce no `CheckResult` and never reach the policy. The client can be tampered with (virtual camera, modified JS), so #1 and #4–#7 run on the server on every captured image, and the server, not the browser, picks the selfie frames it analyses (D-035) and the flash colours (D-045). The dev-only file upload is absent from production builds. |
| No decision or lock without HITL | No tool exists for this. Decision endpoints require the reviewer role. Policy and reviewers are the only writers of `Decision`. |
| 100% separation of the numeric layer from the LLM | **Import-boundary test in CI:** code under `agent/` cannot import `policy/`, `risk/` internals or any `Decision` writer; it reaches numbers only through registered read-only tools. A violation fails the build. |
| Prompt injection via OCR / user fields | Fields are passed as typed tool data, never concatenated into instructions. Covered by the red-team suite. |
| PDPA / biometrics | Camera frames stay in the browser except the card stills and the liveness clip (D-035); the clip is deleted once the decision is made, keeping the reference still and ≤ 4 audit frames. Consent record; images encrypted at rest; no images or full ID numbers sent to the LLM; retention job; delete-on-request endpoint |
| Audit | Every node, tool call, policy run and reviewer action → hash-chained `AuditEvent` |

## 8. Deployment & non-functional
| Concern | Target |
|---|---|
| Deploy | One AWS r6g.large host (ARM64, 2 vCPU, 16 GiB; Ubuntu 24.04 LTS, encrypted gp3 EBS; D-059), Docker Compose: PostgreSQL + pgvector, one API process, one checks worker, AML worker and CPU Triton (one instance/thread per pinned ONNX model). Private checks precede the named Cloudflare Tunnel cutover; only one host's connector is active. The same deploy config can be rehearsed in an isolated local project. Local preparation is not EC2 load-test evidence; load test the host before C4. See `deploy/README.md` |
| CI | Phoenix `self-hosted` pool plus an on-demand macOS ARM64 laptop runner (`team-163-shoxieje`, label `team-163`, initial installer 2.336.0). No service or automatic startup. Change-aware fast checks precede disposable-Postgres API tests; dependency caches remain local to each self-hosted runner without remote cache uploads or global pruning. Every commit on `main` whose check passes deploys itself from the laptop runner (`deploy.yml`, `deploy/ship.sh`: fast-forward, build, private check, rollback on failure; D-061). See `deploy/README.md` and `deploy/runner/README.md` |
| Nightly evals | Run on the host (cron) against `main`, not on hosted CI runners: the models and datasets are too large for them |
| Environments | `local` (compose) until W5; `prod-demo` (the host) from W5, deployed by the manual workflow. |
| Retries | Every write is idempotent (D-039): a route that changes state takes an `Idempotency-Key` and runs through `app.api.idempotency.once()`; the browser sends it through `sendOnce()`, which retries a lost answer with the same key. A retry replays the first answer and never does the work twice. `tests/safety/test_idempotent_writes.py` fails on a write route without the key |
| Onboarding latency | Every check run is a `checkrun` row (`ekyc.service.onboarding.run_check`) with `latency_ms`, per-stage `timings_ms`, `cold_start` and a `trace_id` shared by one onboarding run, plus one JSON log line (`ekyc.checks`, no field values); p50 / p95 per check and stage come from that table, warm runs only; end-to-end target **TBD** in W5 |
| Background jobs | Procrastinate on the same Postgres (D-046): the api enqueues, a worker runs. `worker-monitor` plays the AML replay one business day per job (`replay.advance_day`, `app/jobs.py`, `app/replay.py`) and, in the same transaction, queues that day's LLM investigation (`investigator.run_day`, its own lock `inv-day:<run>:<day>`: the day's alerts of onboarded customers first, then by score, up to 8; an alert with an accepted AI summary is skipped, so a failed or repeated investigation never fails or changes the day); a reviewer re-runs one alert's investigation with `investigator.run_case`. It also loads the demo bank (`bank.populate`, `app/demo_bank.py`): the IBM AML file's accounts and transactions, each onboarded customer bound to a dataset account (an approval with no spare account left opens a provisional `ONB/...` account, which the next load binds), progress and counts in `bank_ingest_run`. The admin pipeline page drives the cohort, the load and the replay (`/api/v1/admin/pipeline`: status, `seed-onboarding` for the synthetic cohort, `populate-bank`); `reset` (API only, no button) returns to a clean slate that keeps staff accounts, decisions and the audit log and removes the deleted captures' images. A job whose worker stops sending heartbeats (killed mid-job) goes back to `todo` within a minute (`jobs.retry_stalled`). Upload admission runs the capture/type/supported-quality gates in the API; the deployment API and checks worker share pinned Triton models. `worker-checks` runs a submitted onboarding session (`POST /onboarding/sessions`), one job per case at a time (`app/onboarding.py`): it reads the session without a lock, runs gates #14 → #13 → #1 before checks #2-#10 through the resumable LangGraph graph (`thread = case id`), and commits each `CheckRun` (with any card fields and `pg_notify`) in its own short transaction as soon as that check returns; #9 searches the face index and enrols the face in one short transaction under an advisory lock, so several `worker-checks` (`CHECKS_WORKERS`) cannot miss each other's duplicate. Only the final short transaction locks `OnboardingSession` `FOR UPDATE`, re-checks `submitted`, and commits the policy decision, review case (when AMBER or RED), audit event and status; the reviewer explainer then runs with no database transaction open and saves its summary in another short transaction. Every job is enqueued inside the request's database transaction (`app.jobs.defer_in_session`) |
| Batch mode | `eval/run_batch.py` calls the **same service layer** as the API (no UI), with LLM-response caching and fixed seeds |
| Reproducibility | Every run writes a manifest: dataset versions, model versions, `thresholds.yaml` hash, prompt versions, git SHA |

### Jobs
A background job and the database change that asks for it commit together or not at all. Routes never open `jobs_app` on a separate connection; they call `app.jobs.defer_in_session(session, task, ...)`, which defers via Procrastinate's `Task.configure(connection=...)` on the `Session`'s active `psycopg` connection inside a `SAVEPOINT`. Because the insert runs in the same Postgres transaction, the job row (and its `pg_notify` wakeup) stays invisible to workers and other connections until the request commits and disappears if it rolls back, while a `queueing_lock` collision (`AlreadyEnqueued`) rolls back only the savepoint so `once()` can still record and commit a 409 response.

### Live review
- **Read:** `GET /api/v1/review/live` (reviewer only) returns in-progress or recently updated (30 min) onboarding sessions with their step, latest outcome, and each policy check's state/score/duration (no image refs or ID numbers).
- **Signal:** writers call `pg_notify('review_live', case_id)` inside their DB transaction so Postgres delivers the notice only on commit; one async psycopg `LISTEN` connection per API process fans it out to connected `GET /api/v1/review/live/stream` SSE queues as `event: changed` (`{"case_id"}`) with no PII, telling the page to re-read.
- **Token:** because `EventSource` cannot send an `Authorization` header, reviewers mint a 2-minute HMAC-SHA256 token (`sub`, `scope: "review_live"`, `exp`, HKDF label `"live-stream"`) via `POST /api/v1/review/live/token` and fetch a new one on reconnect.
- **Why not WebSockets:** the browser never sends anything back; one-way SSE gives built-in reconnect (`retry: 3000`), plain HTTP auth/proxy compatibility (`: ping` keepalives), and zero bidirectional state.

### System rules

Ten rules every change follows. Each names where the code already does it, so you can copy it.
A review that finds a break of one sends the PR back.

1. **One database change is one transaction.** Write everything a step changes, then commit
   once. Never commit half a step.
2. **A job commits with the change that asks for it.** Enqueue with
   `app.jobs.defer_in_session(session, ...)`, never on a second connection
   (see "Jobs" above).
3. **No network call inside a transaction that holds a lock.** An LLM call, a model on a remote
   host or an HTTP request runs with no row lock held. Record a step's result in its own short
   transaction, then run the next step (`CommittingCheckRunRecorder`, `app/onboarding.py`).
4. **Every write is idempotent.** A route that changes state takes `IdempotencyKey` and runs
   through `once()`; the browser sends it through `sendOnce()` (D-039, "Hard rules" in
   `AGENTS.md`).
5. **A signal goes out after commit and carries no data.** `pg_notify` inside the transaction;
   the page reads again through the normal endpoint. A lost or doubled signal does no harm
   (see "Live review" above).
6. **State that follows from other fields is computed, not stored.** The live step comes from
   the session's captures and status (`app/live_review.py` `session_step`); add a column only
   when nothing else can tell you the value.
7. **Know which clock you read.** Domain dates in the AML replay use the business clock
   (`app/replay.py`); a card's date rules use the capture's day (`as_of`); tokens, retention and
   attempt windows use wall time (UTC). Never mix two in one comparison.
8. **A secret link is short and bound.** A token in a URL lives 60 seconds to 2 minutes, names
   one thing and one person, and is signed with its own key derived by label
   (`ekyc/storage/links.py`, `app/live_review.py`, `ekyc.storage._kdf.derive_key`). One master
   key, one label per use, never the same derived key twice.
9. **Personal data is kept only as long as it must be.** Encrypt at rest
   (`ekyc/storage/store.py`, `fields.py`), compare ID numbers by keyed hash, log who viewed it
   (`case.images_viewed`), erase on time or on request (`app/privacy.py`). Logs and audit
   payloads never hold a name, an ID number or an image ref.
10. **An error is a code the caller can act on.** `HTTPException(status, {"code": "..."})` at
    the route. A route your role may not use is 403, a record that is not yours is 404
    (`SESSION_NOT_FOUND`), a state that forbids the action is 409.

## 9. Open questions
- [ ] D-016 deepfake eval set
- [ ] Do applicants see SHAP / rule-trace detail, or only reviewers? (Proposal: reviewers only.)
