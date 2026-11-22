# agent/onboarding

**Owner:** M2.

The LangGraph onboarding graph (architecture §3). Now: a placeholder loop planner -> run_check
-> planner -> finish, with the fixed fallback order (B3). The graph state is checkpointed per
case when a checkpointer is handed in (`checkpoint.py`: the serializer allow-list; the tables
come from an Alembic migration; the case id is the thread). Next: upload / retake / consent
nodes, `request_retake` and `request_document` edges, the explainer.

**Contract:** the planner outputs only a schema-valid `PlannerAction`; anything else falls back
to `fallback_action()`. Policy runs after the graph in `ekyc.service`, never inside this package.
Applicant-facing text comes from approved message templates (`user_message_key`, D-020).
