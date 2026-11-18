# Incident log

> Anything that broke on the deployed demo or in a final-checkpoint run. Sev1/2 → postmortem within 48 h.

| ID | Date | Sev | What broke | Impact | Fix | Follow-up (action / new test case) | Owner |
|---|---|---|---|---|---|---|---|
| INC-2026-11-18-01 | 2026-11-18 | Sev2 (pre-deploy) | The reintroduced `backend/Proj_test` agent bypassed S-13; OCR/liveness `ERROR` could still produce `GREEN` / `APPROVED` | A synthetic local reproduction returned `GREEN`; no deployment evidence is available in this workspace | Removed the tracked prototype; batch runs now use `ekyc.service` and the deterministic policy | `test_legacy_agent_outside_the_import_boundary_is_not_present`; `test_postgres_checkpointer_persists_onboarding_state` | M2 |
