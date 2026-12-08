# contracts

**Owner:** the slice that builds against a model fills it in; the Lead has the final say when
two slices disagree.
**Status:** a skeleton. The member who builds against a model fills it in and changes it in their
own PR; a change to a model another slice reads is called out in the PR and that owner is told.

The only thing modules share. One module per object; nothing is re-exported from `__init__`.

| Module | Models | Source |
|---|---|---|
| `check.py` | `CheckResult`, `CheckInput` | architecture §5 (CheckInput is a first draft) |
| `decision.py` | `Decision`, `RuleHit` | architecture §5. `Decision.label` is the short deterministic reviewer-facing reason for its colour. Kept out of `ekyc.agent` by the import boundary |
| `planner.py` | `PlannerAction`, `PlannerPlan` | architecture §5 |
| `applicant.py` | `ApplicantProfile`, `Attempt`, `SessionSummary` | data.md §3, first draft |
| `case.py` | `Case` | first draft: open -> in_review -> decided |
| `audit.py` | `AuditEvent` | first draft: prev_hash, hash, actor, type, payload_ref |
| `alert.py` | `Alert`, `InvestigationNote`, `FeatureContribution`, `TransactionExplanation`, `AlertExplanation` | first draft |
| `transaction.py` | `Transaction`, `TotalsByCurrency` | data.md §3; the finance tools' input and output (M3) |
| `finance.py` | `FinanceWindow`, `AccountSummary`, `AmountTotals`, `UsdEstimate`, `RelatedAccounts` and their parts | data.md §5, D-049; the finance tools' window and results (M3) |
| `capture.py` | `CardCapture` | D-033: one card side as uploaded, the Lead -> M1 handoff for #1-#4 |
| `admission.py` | `CardAdmission` | Server quality and document support/side feedback, including bounded recovery and review; no fraud scores |
| `liveness.py` | `LivenessCapture`, `LivenessFrame` | D-035: the Lead -> M1 handoff for #5-#7, #9 |
| `thresholds.py` | `Thresholds` (schema of `policy/thresholds.yaml`) | first draft |
| `chatbot.py` | `ToolResponse`, `ToolMeta`, `RefusalData`, and each reviewer assistant tool's params and data (`TOOL_MODELS`) | the assistant's tool contract with the decisions in its docstring; the tools (`app/chatbot/`) and the assistant (`ekyc.agent`) read it. Standard library and pydantic only |
| `chatbot_api.py` | `ChatRequest`, `ChatResponse`, `ChatBlock`, `ChatDataScope`, `ChatFollowup`, `AssistantContext`, `ChatFeedbackRequest`, `ChatFeedbackResponse`, `AmlRules`, `validate_tool_output` | the assistant's HTTP and output-audit contracts; imports the tool models from `chatbot.py` under `contracts-leaf` |

Rules: models are frozen and reject unknown fields. They carry references, never raw images or
full ID numbers. Every tool's input/output schema also lands here when the tool is built.
