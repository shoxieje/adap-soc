# agent/onboarding

**Owner:** Lead.

The LangGraph onboarding graph (architecture §3). Now: a placeholder loop planner -> run_check
-> planner -> finish, with the fixed fallback order (B3). Next (W1-W2): upload / retake /
consent nodes, `request_retake` and `request_document` edges, the Postgres checkpointer (case
memory), the explainer.

**Contract:** the planner outputs only a schema-valid `PlannerAction`; anything else falls back
to `fallback_action()`. Policy runs after the graph in `ekyc.service`, never inside this package.
Applicant-facing text comes from approved message templates (`user_message_key`, D-020).
