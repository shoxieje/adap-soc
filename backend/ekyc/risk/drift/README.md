# risk/drift: drift monitor (E5)

**Owner:** M3. Built (`psi.py`): deterministic PSI (`compute_psi`, `build_bin_profile`, `compute_day_drift`, `compute_drift_from_profile`) per feature (`DRIFT_FEATURES`) and model score; flag PSI > 0.2 (`PSI_FLAG_THRESHOLD`). `ekyc.service.monitoring.drift_baseline` scores the 3 train days before the first replay day (the D-042 lookback) once per worker; `app/replay.py` writes one `drift_report` row per replayed day against it.
