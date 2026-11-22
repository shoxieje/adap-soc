# risk/drift: drift monitor (E5)

**Owner:** M3. Built (`psi.py`): deterministic PSI (`compute_psi`, `build_bin_profile`, `compute_day_drift`, `compute_drift_from_profile`) per feature (`DRIFT_FEATURES`) and model score; flag PSI > 0.2 (`PSI_FLAG_THRESHOLD`). `app/replay.py` persists one `DriftReportRow` (`drift_report`) per replayed business day compared against Day 1's baseline profile.
