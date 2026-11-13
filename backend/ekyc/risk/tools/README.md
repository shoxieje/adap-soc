# risk/tools: finance tools

**Owner:** M3. Not built yet (W1: `finance_tools` with `Decimal`; W3: investigator tools).
Exact arithmetic on money, aggregates (exact `Decimal` totals **per currency**, never added
across currencies), account summaries, graph neighbourhood, SHAP lookup.
**Contract:** read-only; typed pydantic input and output (frozen at C0); every figure the
investigator quotes comes from one of these calls. The service layer registers them for the
agent; the agent never imports this package.
