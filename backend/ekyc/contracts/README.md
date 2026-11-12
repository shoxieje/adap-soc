# contracts

**Owner:** Lead (final say), M2 (drafts and changes). Everyone else: consulted.
**Status:** DRAFT. Frozen at C0 (W1 Wednesday, 2026-11-18). After that, a change needs the Lead
and a decision-log row.

The only thing modules share. One module per object; nothing is re-exported from `__init__`.

| Module | Models | Source |
|---|---|---|
| `check.py` | `CheckResult`, `CheckInput` | architecture §5 (CheckInput is a first draft) |
| `decision.py` | `Decision`, `RuleHit` | architecture §5. Kept out of `ekyc.agent` by the import boundary |
| `planner.py` | `PlannerAction` | architecture §5 |
| `applicant.py` | `ApplicantProfile`, `Attempt`, `SessionSummary` | data.md §3, first draft |
| `case.py` | `Case` | first draft: open -> in_review -> decided |
| `audit.py` | `AuditEvent` | first draft: prev_hash, hash, actor, type, payload_ref |
| `alert.py` | `Alert`, `InvestigationNote` | first draft |
| `liveness.py` | `LivenessCapture`, `LivenessFrame` | D-035: the Lead -> M1 handoff for #6 |
| `thresholds.py` | `Thresholds` (schema of `policy/thresholds.yaml`) | first draft |

Rules: models are frozen and reject unknown fields. They carry references, never raw images or
full ID numbers. Every tool's input/output schema also lands here before C0.
