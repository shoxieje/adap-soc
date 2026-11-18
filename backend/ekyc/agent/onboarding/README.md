# agent/onboarding

**Owner:** M2.

The LangGraph onboarding graph (architecture §3). W1 implements the planner -> run_check loop
with the fixed fallback order (B3), injected stub checks, and an injected checkpointer. The batch
runner uses `PostgresSaver`; unit tests use `InMemorySaver`. Upload / retake / consent nodes,
`request_retake` and `request_document` edges, and the explainer follow in W2.

**Contract:** the planner outputs only a schema-valid `PlannerAction`; anything else falls back
to `fallback_action()`. Policy runs after the graph in `ekyc.service`, never inside this package.
Applicant-facing text comes from approved message templates (`user_message_key`, D-020).
