# risk/txn: #11

**Owner:** M3. Offline fraud detector (L1 only, not in the live replay). XGBoost + TreeSHAP on PaySim (time split by `step`, `scale_pos_weight`), velocity
rules as baseline B1. Second benchmark: IEEE-CIS (#11b, L1 only, never redistributed). Training: `train.py` (TXN-1), `train_ieeecis.py` (TXN-1b) (D-038).
**Contract:** `TXN_ANOMALY.run()` -> `CheckResult` (`higher_is_riskier`); SHAP values go to
`evidence` by reference.

Data: `data.py` reads PaySim light (only the columns #11 may use, account names hashed to 64 bits, never the balance columns or `isFlaggedFraud`) and `split.py` freezes `data/manifests/paysim-split-v1.json` (steps: train first 70%, val next 15%, test the rest; written once). `python -m ekyc.risk.txn.split [--write]`. The label count of the test part goes to the manifest only, never to the screen.

Model: `train.py` (`python -m ekyc.risk.txn.train [--spw-power 0.5]`) fits XGBoost on the train steps, stops early on the val `aucpr`, and writes `data/weights/txn-1/<run>/` (git-ignored). `features.py` holds the 18 inputs and B1 (three per-step velocity rules, the same minimums as #12). The test part is never selected or scored here; the run is not pinned in `models.yaml`.
