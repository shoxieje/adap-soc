# risk: transactions and graph

**Owner:** M3.

| Subpackage | What |
|---|---|
| `txn/` | #11 transaction anomaly: PaySim pipeline, XGBoost + SHAP, velocity rules (B1); IEEE-CIS #11b benchmark |
| `graph/` | #12 graph features on PaySim's sender -> receiver graph; IBM AML HI-Small model #12b |
| `tools/` | Read-only finance tools for the investigator: exact `Decimal` arithmetic, aggregates, summaries |
| `drift/` | PSI on features and scores, alert rate per window (E5) |
| `replay/` | Replays a transaction window in time order through scoring -> alerts |

**Contract:** #11 and #12 implement the same `Check` interface as the onboarding checks and
return `CheckResult`. Alerts are opened by policy rule T1; nothing here locks an account or
imports `ekyc.agent`, `ekyc.policy` or `contracts.decision`. Money is `Decimal`, never `float`.
PaySim balance columns are never features (leakage, data.md §3).
