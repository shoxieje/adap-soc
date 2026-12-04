# agent/onboarding

**Owner:** M2.

A bounded LangGraph planner orders every required check once. The deterministic dispatcher
runs injected admission checks sequentially (generic capture quality #14, document type #13,
supported-card quality #1), stops on a non-pass,
then dispatches eligible downstream checks in parallel prerequisite waves. The checkpointer
persists each case; completed runs start fresh on a replacement capture. Policy is applied by
`ekyc.service` after the graph, including retake/replacement/uncertain recovery and explicit
human review. The LLM cannot alter gates or approve, reject or lock.

**Contract:** only schema-valid `PlannerPlan` actions; unavailable or invalid LLM output uses
`fallback_plan()`. Fixed applicant message templates expose quality/support guidance only.
