# risk/txn: #11

**Owner:** M3. Offline fraud detector (L1 only, not in the live replay). XGBoost + TreeSHAP on PaySim (time split by `step`, `scale_pos_weight`), velocity
rules as baseline B1. Second benchmark: IEEE-CIS (#11b, L1 only, never redistributed). Training: `train.py` (TXN-1), `train_ieeecis.py` (TXN-1b) (D-038).
**Contract:** `TXN_ANOMALY.run()` -> `CheckResult` (`higher_is_riskier`); SHAP values go to
`evidence` by reference.
