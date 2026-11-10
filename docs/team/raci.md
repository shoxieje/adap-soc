# RACI / ownership matrix

> R = does the work · A = final say (one per row) · C = consulted · I = informed
> 5.5-week plan: each person owns a vertical slice end to end. Replace role names with people in the [team roster](team-roster.md).
> **Deputy for the Lead's slice (agent, policy, guardrails): TBD when the roster is filled.** The deputy pairs on it from W1 and can run it alone.

| Area | Lead | M1 Document | M2 Biometrics + deploy | M3 Risk & data | M4 Product (web + API) |
|---|---|---|---|---|---|
| Brief interpretation, PRD, scope | A/R | C | C | C | C |
| Contracts (`contracts/`) | A/R | C | C | C | C |
| LangGraph onboarding agent, prompts, templates | A/R | I | I | I | C |
| Guardrails + L3 safety suite + import-boundary test | A/R | I | I | C | C |
| Policy, thresholds, rule trace | A/R | C | C | C | I |
| Attempt pattern #10 | C | I | A/R | I | I |
| Case memory | A/R | I | I | I | C |
| Batch runner (L2), ablation flags, final report generator, CI | A/R | C | C | C | C |
| Investigator agent | A/R | I | I | C | C |
| Investigator tools (read-only) | C | I | I | A/R | I |
| Quality gate #1, OCR #2, CCCD rules #3, forgery score #4 | C | A/R | I | I | I |
| Blacklist #8 | C | A/R | I | C | I |
| Synthetic CCCD generator (`gen_cccd.py`, a library) | I | A/R | C | I | I |
| Face match #5, liveness #6, deepfake #7, duplicates #9 | C | I | A/R | I | I |
| Synthetic applicant set (`gen_applicants.py`, L2 input) | C | C | A/R | C | I |
| Cloud VM, Docker images, CD | C | I | A/R | I | C |
| PaySim #11 + IEEE-CIS #11b, SHAP, velocity rules, finance tools | C | I | I | A/R | I |
| Graph features #12, IBM AML #12b | C | I | I | A/R | I |
| Transaction replay job, transaction leg of L2, drift monitor (E5) | C | I | I | A/R | C |
| Shared L1 metrics harness (fixed-recall false-alarm rate, CIs), results tables | C | C | C | A/R | I |
| Elliptic benchmark #12c | C | I | R | A | I |
| Datasets & data doc | C | R | R | A/R | I |
| Web app (React), auth/roles, upload wizard | C | I | I | I | A/R |
| HITL queue, reviewer console, audit log, encrypted storage | C | I | I | I | A/R |
| Evidence page, `verify-audit`, tamper demo (E6) | C | I | I | I | A/R |
| Vietnamese wording, demo script, slides | C | I | I | I | A/R |
| Compliance notes | A | I | C | C | R |
| L1 results rows + miss analysis | A | R | R | R | I |
| Final report | A/R | C | C | C | R |
