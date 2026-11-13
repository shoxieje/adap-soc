# risk: transaction monitoring (AML first, then fraud)

**Owner:** M3.

| Subpackage | What |
|---|---|
| `aml/` | #12 AML detector, the live transaction model and the top priority: graph features + velocity rules (`rules.py`) -> XGBoost + SHAP on IBM AML HI-Small; Elliptic #12b benchmark |
| `txn/` | #11 fraud detector, offline (L1 only): PaySim, XGBoost + SHAP, the velocity rules from `aml/rules.py` that apply (B1); IEEE-CIS #11b benchmark. May import `aml/`; `aml/` never imports `txn/` |
| `tools/` | Read-only finance tools for the investigator: exact `Decimal` arithmetic, aggregates, summaries |
| `drift/` | PSI on features and scores, alert rate per window (E5) |
| `replay/` | Replays a transaction window in time order through scoring -> alerts |

**Contract:** #11 and #12 implement the same `Check` interface as the onboarding checks and
return `CheckResult`. Only #12 opens alerts, through policy rule T1 on its score alone. Nothing
here locks an account or imports `ekyc.agent`, `ekyc.policy` or `contracts.decision`. Money is `Decimal`, never `float`.
PaySim balance columns are never features (leakage, data.md §3).
