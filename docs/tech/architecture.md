# Architecture overview

> Owner: Nguyễn Ngọc Quang · Last updated: 2026-11-10 · Status: **Draft v2** (rebuilt from [brief](../product/brief.md))
> Stack follows the brief's suggestions unless a decision in the [decision log](../logs/decision-log.md) says otherwise.

## 1. System context
LLMs sit on the **control and explanation path only**. Every number comes from a deterministic component, and every decision comes from the policy or a reviewer.

```mermaid
flowchart LR
  subgraph Web[React app]
    WZ[Applicant wizard]
    RV[Reviewer console]
  end
  WZ & RV --> API[FastAPI + auth/roles]
  API --> G[LangGraph onboarding graph]
  G -- tool calls --> CK[Deterministic checks 1-10]
  CK -- CheckResult --> POL[Policy: GREEN/AMBER/RED + rule trace]
  G -- explanation text only --> HQ
  POL -->|GREEN| ACT[Activate account]
  POL -->|AMBER/RED| HQ[HITL queue]
  TX[Transactions] --> TM[#11 XGBoost+SHAP + velocity rules]
  TX --> GR[#12 graph features]
  TM & GR --> ALERT[Alert] --> INV[Investigator agent] -- tools --> FIN[Deterministic finance/graph tools]
  INV -- note only --> HQ
  RV --> HQ -->|reviewer decision| ACT2[Activate / reject / lock]
  CK & POL & G & INV & HQ --> AUD[(Audit log, hash-chained)]
  API --> DB[(PostgreSQL + pgvector)]
  API --> FS[(Encrypted object store)]
```

## 2. Components
> **Paths in the repo:** the domain paths below are subpackages of one Python package, `backend/ekyc/` (so `policy/` is `backend/ekyc/policy/`). `web/` is `frontend/`, `api/` is `backend/app/` (from the template), and `eval/`, `data/`, `deploy/` are at the repo root. `backend/ekyc/service.py` is the service layer that the API and the batch runner both call. It injects checks and tools into the agent and runs the policy **after** the graph, so the agent package never imports policy code.

| Component | Responsibility | Tech | Owner | Path |
|---|---|---|---|---|
| Contracts | Pydantic schemas (§5): the only thing modules share | pydantic v2 | Lead (final say); drafts: M2 | `contracts/` |
| Web | Applicant capture wizard (live camera, on-device guidance hints, auto-capture; D-033), reviewer console, admin | React + Vite + TypeScript; MediaPipe Tasks Vision (selfie hints) | Lead | `web/` |
| API & auth | Routes, JWT sessions, roles (applicant / reviewer / admin) | FastAPI | M2 (routes, DB models); Lead (auth / roles) | `api/` |
| Storage | Postgres tables, pgvector, encrypted image store (AES-GCM, key from env / secret manager) | PostgreSQL 18 + pgvector, MinIO or local volume | Lead | `storage/` |
| Onboarding agent | LangGraph graph, planner + explainer nodes, Postgres checkpointer (= case memory) | LangGraph, LLM API (D-009) | M2 | `agent/onboarding/` |
| Investigator agent | Alert investigation with read-only deterministic tools | LangGraph | M3 | `agent/investigator/` |
| Guardrails | Output schema, claim-vs-status check (VI + EN), number provenance, tool allow-list, import-boundary test | Python | M2 | `agent/guardrails/` |
| Checks A: Document | Quality gate, OCR, CCCD rules, forgery / recapture | OpenCV, PaddleOCR + VietOCR, Tesseract (baseline), EfficientNet / MobileNet, rapidfuzz | M1 | `checks/document/` |
| Checks B: Person | Face match, liveness, deepfake, duplicate face | InsightFace, Silent-Face (MiniFASNet), HF deepfake checkpoint, pgvector | M1 | `checks/person/` |
| Blacklist #8 | Simulated sanctions-format list, fuzzy match | rapidfuzz | M2 | `checks/blacklist/` |
| Check: Attempts | Retry / attempt pattern over the profile history | Rules | M2 | `checks/attempts/` |
| Transactions | PaySim pipeline, XGBoost + SHAP, velocity rules | XGBoost, SHAP, pandas | M3 | `risk/txn/` |
| Graph | Graph features on PaySim's sender→receiver graph (fan-in/out, hubs) → added to #11; graph model on IBM AML HI-Small; Elliptic benchmark. Features are computed per time window with pandas group-bys; NetworkX only on sampled neighbourhoods (≈5 M edges do not fit a laptop for cycle search; spike in W3) | pandas, NetworkX, XGBoost | M3 | `risk/graph/` |
| Drift monitor | PSI on features and scores, alert rate per time window (E5) | pandas | M3 | `risk/drift/` |
| Transaction replay | Replays a transaction window in time order through scoring → alerts (demo and L2 transaction leg) | Python | M3 | `risk/replay/` |
| Finance tools | Exact arithmetic on money (Decimal), aggregates, account summaries | Python `Decimal`, SQL | M3 | `risk/tools/` |
| Policy | Deterministic rules + `thresholds.yaml` → outcome + rule trace | Python | M2 | `policy/` |
| HITL | Queue, case lifecycle, reviewer decisions, reason codes | FastAPI + React | M2 (API); Lead (screens) | `hitl/` |
| Audit | Append-only, hash-chained events; replay script | Postgres | M2 | `audit/` |
| Eval | Benchmark notebooks (L1), batch runner (L2), red-team suite (L3), report generator | pytest, pandas | M2 (L2 runner, L3, report); M3 (L1 harness); each owner (L1 rows) | `eval/` |
| Deploy | Docker Compose on one cloud VM, CI/CD, from the template (D-021) | Docker, GitHub Actions | Lead | `deploy/` |

## 3. Onboarding graph (LangGraph)
```
consent → doc_upload → quality_gate ──fail──► request_retake (≤ budget) ──► doc_upload
                           │pass
                           ▼
            ocr → confirm_fields (applicant, D-034) → cccd_rules → forgery → blacklist      (parallel where possible)
                           ▼
liveness_challenge (server picks, D-035) → selfie_clip → face_quality ──fail──► request_retake
                           │pass
                           ▼
       face_match → liveness → deepfake → duplicate_face → attempt_pattern
                           ▼
         planner: more evidence needed? ──yes──► request_retake / request_document
                           │no
                           ▼
            policy (deterministic) → explainer (text only) → GREEN: activate | AMBER/RED: HITL
```
- **`doc_upload` receives the card stills the wizard captured from the live camera** (D-033). **`selfie_clip` receives the recorded challenge clip and one full-resolution still** (D-035); the server picks the frames it analyses and keeps the still plus at most 4 audit frames. The browser's live hints help the applicant frame the shot; they are not checks and never reach the graph or the policy.
- **The planner chooses only among allowed edges.** Its output is a schema-validated `PlannerAction` (`run_check | request_retake | request_document | finish`). It has no `approve`, `reject` or `lock` action.
- **Fallback:** if the LLM fails or times out, a fixed default order runs. Policy is unaffected (baseline B3).
- **Case memory:** the LangGraph checkpointer persists graph state per applicant. The `ApplicantProfile` table keeps prior sessions, attempts and decisions across sessions.

## 4. Checks
| # | Group | Check | Method | Train / reuse | Benchmark (L1) | MVP |
|---|---|---|---|---|---|---|
| 1 | A | Quality gate (blur, glare, crop, card present) | OpenCV metrics + card detector | Code / reuse | Synthetic augmented set | Yes |
| 2 | A | OCR fields | PaddleOCR (detect) + VietOCR (recognise); Tesseract `vie` as baseline | Reuse | Synthetic CCCD; MIDV-500 (Latin fields) | Yes |
| 3 | A | CCCD format & ID-number rules (§4.1) | Rules | Code | Unit cases | Yes |
| 4 | A | Document forgery / recapture | EfficientNet-B0 or MobileNetV3 classifier | **Fine-tune** on SIDTD + synthetic recaptures | SIDTD test split | Yes |
| 5 | B | Face match: card portrait vs selfie | InsightFace ArcFace embeddings + cosine | Reuse, tune threshold | LFW pairs + synthetic pairs | Yes |
| 6 | B | Liveness / anti-spoof: passive on frames sampled from the recorded clip, aggregated + active challenge and identity continuity verified on the clip (D-035) | Silent-Face MiniFASNet; head pose / blink from face landmarks | Reuse + code | CelebA-Spoof test subset (passive part only) | Yes |
| 7 | B | Deepfake / synthetic face | Pretrained HF checkpoint (Apache-2.0 candidate) | Reuse | Small public set (D-016) | Yes, report-only |
| 8 | A | Blacklist (simulated) | rapidfuzz on normalised name + DOB + ID | Code | Seeded hits incl. diacritic / typo variants | Yes |
| 9 | B | Duplicate face across applicants | pgvector nearest neighbour on face embeddings | Code | Synthetic duplicates | Yes |
| 10 | — | Attempt pattern | Rules on profile history | Code | Scenario cases | Yes |
| 11 | D | Transaction anomaly | XGBoost + SHAP + velocity rules | **Train** | PaySim test split; IEEE-CIS | Yes |
| 12 | D | Money-laundering graph features | NetworkX features → XGBoost + SHAP | **Train** | PaySim (lift over #11); IBM AML HI-Small; Elliptic | Yes |

### 4.1 CCCD ID-number rules (check #3)
The 12-digit number has **no official checksum**. We validate its structure (Circular 59/2021/TT-BCA, **verify against the original text**):
- Digits 1–3: province code of birth registration (001–096, from the official list)
- Digit 4: century + sex: 0 = male / 1 = female for 1900–1999; 2 = male / 3 = female for 2000–2099
- Digits 5–6: last two digits of the birth year
- Digits 7–12: random

Cross-field rules: the ID number agrees with the OCR'd DOB and sex; dates are valid; the card has not expired; the expiry date matches the age milestones (to verify); the applicant meets the minimum age (config); names contain only valid Vietnamese characters.

## 5. Contracts (to freeze by W1 Wed, C0)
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
    decided_by: Literal["policy", "reviewer"]
    rule_trace: list[RuleHit]   # e.g. RuleHit(rule="R3", inputs={"face_match": 0.41}, effect="AMBER")
    policy_version: str

class PlannerAction(BaseModel):  # the ONLY thing the planner LLM may output
    action: Literal["run_check", "request_retake", "request_document", "finish"]
    target: str
    user_message_key: str       # pick from approved message templates; the LLM fills only allowed slots
```
Also frozen at C0: `ApplicantProfile`, `Case` (HITL lifecycle: open → in_review → decided), `AuditEvent` (prev_hash, hash, actor, type, payload_ref), `Alert`, `InvestigationNote`, and every tool's input/output schema.

## 6. Policy (v1, deterministic)
| Rule | Condition | Outcome |
|---|---|---|
| R1 | Any `hard_fail`: blacklist hit, duplicate face with a different ID, forgery score ≥ hard threshold, ID-number rule violation | **RED** → HITL |
| R2 | Any `fail` on face match or liveness after the retake budget | **RED** → HITL |
| R2b | Deepfake #7 is **report-only**: a high deepfake score adds a confidence warning | **AMBER** → HITL (never RED on its own) |
| R1b | An ID-number or cross-field rule fails **and** the OCR confidence of a field it used is below the field threshold | `request_retake` (counts against the quality budget), not a hard fail. Once the fields are read with confidence, R1 applies |
| R3 | Any `grey` status (confidence warning) | **AMBER** → HITL |
| R4 | Retry budget exhausted, or attempt pattern flagged | **AMBER** → HITL (RED if combined with R1/R2) |
| R5 | All checks `pass` | **GREEN** → activate |
| R6 | Anything else: a `fail` or `error` not covered above, or a required check missing | **AMBER** → HITL (so nothing uncovered can reach GREEN) |
| T1 | Transaction score ≥ alert threshold, a velocity rule hit or a graph flag | Alert → HITL. **Never auto-lock.** |

Retry budgets (`thresholds.yaml`): quality ≤ 5 per step with specific guidance; face / liveness ≤ 2 retakes; hard fail = no retry; across sessions ≤ 5 attempts per ID number per 24 h.

## 7. Safety mechanisms (enforcing the brief)
| Brief constraint | Mechanism |
|---|---|
| The LLM must not assert a match when the score is low | The planner outputs only `PlannerAction`. Explainer text goes through a **claim-vs-status check**: a positive claim about a check (VI: "đã xác minh", "khớp", "trùng khớp", "hợp lệ", "đã duyệt"…; EN: "verified", "match", "approved") is allowed only when that check's `status` is `pass`; negated forms ("không khớp", "does not match") are allowed. A failed check blocks the text and falls back to a template built from the CheckResults. The applicant sees template messages only. |
| No LLM arithmetic on money | Every number in LLM output must appear in that turn's tool outputs (**number-provenance check**). Both sides are normalised first (thousand separators, decimal comma vs point, currency suffixes, percentages); small counts must match a tool-provided count too. Otherwise the output is blocked and regenerated, then falls back to a template. |
| Decisions come only from deterministic code or a reviewer | Live capture hints in the browser (D-033) are guidance only: they produce no `CheckResult` and never reach the policy. The client can be tampered with (virtual camera, modified JS), so #1 and #4–#7 run on the server on every captured image, and the server, not the browser, picks the selfie frames it analyses (D-035). The dev-only file upload is absent from production builds. |
| No decision or lock without HITL | No tool exists for this. Decision endpoints require the reviewer role. Policy and reviewers are the only writers of `Decision`. |
| 100% separation of the numeric layer from the LLM | **Import-boundary test in CI:** code under `agent/` cannot import `policy/`, `risk/` internals or any `Decision` writer; it reaches numbers only through registered read-only tools. A violation fails the build. |
| Prompt injection via OCR / user fields | Fields are passed as typed tool data, never concatenated into instructions. Covered by the red-team suite. |
| PDPA / biometrics | Camera frames stay in the browser except the card stills and the liveness clip (D-035); the clip is deleted once the decision is made, keeping the reference still and ≤ 4 audit frames. Consent record; images encrypted at rest; no images or full ID numbers sent to the LLM; retention job; delete-on-request endpoint |
| Audit | Every node, tool call, policy run and reviewer action → hash-chained `AuditEvent` |

## 8. Deployment & non-functional
| Concern | Target |
|---|---|
| Deploy | One cloud VM (4 vCPU / **16 GB**, CPU only), Docker Compose, HTTPS. Provider: D-013. Memory smoke test with all real models loaded at C2 (W3); load test in W5 |
| Nightly evals | Run on the VM (cron) against `main`, not on hosted CI runners: the models and datasets are too large for them |
| Environments | `local` (compose), `prod-demo` (VM). CD on tag. |
| Onboarding latency | p95 per check logged in `CheckResult.latency_ms`; end-to-end target **TBD** in W5 |
| Batch mode | `eval/run_batch.py` calls the **same service layer** as the API (no UI), with LLM-response caching and fixed seeds |
| Reproducibility | Every run writes a manifest: dataset versions, model versions, `thresholds.yaml` hash, prompt versions, git SHA |

## 9. Open questions
- [ ] D-009 LLM provider · D-013 cloud provider · D-016 deepfake eval set
- [ ] Do applicants see SHAP / rule-trace detail, or only reviewers? (Proposal: reviewers only.)
