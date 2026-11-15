# risk/tools: finance tools

**Owner:** M3. Built: `finance.py` (`paid_by`: exact `Decimal` totals of what an account sent,
per currency). Next: what an account received and account summaries over a window (W1);
investigator tools, graph neighbourhood and SHAP lookup (W3).
**Contract:** read-only; typed pydantic input and output (`ekyc.contracts.transaction`:
`Transaction` in, `TotalsByCurrency` out). Totals are **per currency**, never added across
currencies, and there is no grand total to quote. Every figure the investigator quotes comes
from one of these calls. The service layer registers them for the agent; the agent never
imports this package.
