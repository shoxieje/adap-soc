# risk/aml: #12 AML detector

**Owner:** M3. The live transaction model and the top priority in transaction monitoring.
Per-account graph features per time window on IBM AML HI-Small (pandas group-bys; NetworkX only
on sampled neighbourhoods) + velocity rules (`rules.py`, binary features that also show up as
evidence on the alert) -> XGBoost + TreeSHAP. Amount features use the fixed FX table `fx_v1`
(data.md §5). Elliptic benchmark (#12b, L1 only). Training: `train.py` (AML-1), `train_elliptic.py` (AML-1b) (D-038, CONTRIBUTING "Train a model").
Data: `data.py` reads `HI-Small_Trans.csv` (`load_hismall`: `txn_id` = source row index, accounts as
`<bank>/<account>`) and cuts it by the frozen split (`load_manifest`, then `rows_in`, which fails on a
frame that is not the frozen file); `python -m ekyc.risk.aml.split --write` froze
`data/manifests/ibmaml-hismall-split-v1.json` and refuses to overwrite it.
**Contract:** `AML_DETECTOR.run()` -> `CheckResult` (`higher_is_riskier`).
