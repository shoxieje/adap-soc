# agent/investigator

**Owner:** Lead. Tools: M3 (`ekyc/risk/tools/`).

Not built yet (skeleton W3, complete W4). Investigates an `Alert` with registered read-only
tools (account summary, aggregates, graph neighbourhood, SHAP, rule trace) and writes an
`InvestigationNote`.

**Contract:** every number in a note comes from that turn's tool outputs (number provenance,
eval-plan S-3). It never computes an amount (S-4) and never locks an account (S-8). Tools are
injected by the service layer; this package imports no `ekyc.risk` code.
