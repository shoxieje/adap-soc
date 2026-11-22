# Test reads

Every read of a sealed test result, appended by `ekyc.registry.read_sealed` (D-038 (1)): only
the active run in `backend/ekyc/models.yaml` may read it. Commit the new row with the run's
experiment-log entry. Two rows for the same model id mean test was used to choose: say so in
the review.

| Date | Run | File | File SHA-256 |
|---|---|---|---|
