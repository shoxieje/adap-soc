# RACI / ownership matrix

> R = does the work · A = final say (one per row) · C = consulted · I = informed
> Team of four: the Lead and three members. The Lead owns the frontend, all deployment, code review and PM work. The three member slices are sized equally. Names are in the [team roster](team-roster.md).
> **Technical deputy: M2** (owns the agent and policy core; can run integration when the Lead is away).

| Area | Lead | M1 Identity checks | M2 Agent, policy & case backend | M3 Risk, investigation & evaluation harness |
|---|---|---|---|---|
| Brief interpretation, PRD, scope, PM communication | A/R | C | C | C |
| Code review (every PR), sprint planning, logs | A/R | I | I | I |
| Contracts (`contracts/`): each model filled in by the slice that builds against it | A | R | R | R |
| Web app (React): wizard, reviewer console, alert view, admin, evidence page | A/R | I | C | C |
| Auth / roles, encrypted image store | A/R | I | C | I |
| Deploy host + Cloudflare Tunnel (W5), Docker images, CI, nightly cron, load test | A/R | I | C | I |
| Vietnamese wording, demo script, slides | A/R | C | C | C |
| Quality gate #1, OCR #2, CCCD rules #3, forgery score #4 | C | A/R | I | I |
| Face match #5, liveness #6, deepfake #7, duplicate face #9 | C | A/R | I | I |
| Synthetic CCCD generator (`gen_cccd.py`) | I | A/R | I | I |
| Synthetic applicant set (`gen_applicants.py`, L2 input) | C | A/R | C | I |
| LangGraph onboarding agent, prompts, message templates | C | I | A/R | I |
| Policy, thresholds, rule trace | C | C | A/R | C |
| Guardrails + L3 safety suite + import-boundary test | C | I | A/R | C |
| Case memory | C | I | A/R | I |
| API routes, DB models, HITL case lifecycle | C | I | A/R | I |
| Audit log (hash-chained), `verify-audit` | C | I | A/R | I |
| Blacklist #8, attempt pattern #10 | C | C | A/R | I |
| Batch runner (L2), case ledger, report generator, ablations | C | C | A/R | C |
| AML detector #12 (IBM AML HI-Small: graph features, velocity rules, SHAP), Elliptic #12b | C | I | I | A/R |
| Fraud detector #11 (PaySim) + IEEE-CIS #11b, finance tools | C | I | I | A/R |
| Investigator agent + its read-only tools | C | I | C | A/R |
| Reviewer assistant: chat API, guardrails, eval (`eval/chatbot/`) | C | A/R | C | C |
| Reviewer assistant's read-only tools (`app/chatbot/`), its turn record | C | C | I | A/R |
| Transaction replay, transaction leg of L2, drift monitor (E5) | C | I | C | A/R |
| Shared L1 metrics harness (fixed-recall false-alarm rate, CIs) | C | C | C | A/R |
| Datasets & data doc | C | R | I | A/R |
| L1 results rows + miss analysis | A | R | R | R |
| Compliance notes | A/R | C | C | C |
| Final checkpoint run, final report | A/R | R | R | R |
