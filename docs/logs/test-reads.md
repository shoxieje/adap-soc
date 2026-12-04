# Test reads

Every read of a sealed test result, appended by `ekyc.registry.read_sealed` (D-038 (1)): only
the active run in the nominated evaluation registry may read it. A serving registry or an
explicit isolated evaluation snapshot supplies that nomination; the snapshot does not deploy
a model or change the serving pin. Commit the new row with the run's experiment-log entry.
Identify each read by model/run, frozen workflow and dataset. Repeated reads of the same test,
or comparisons used to select a model/workflow, must be disclosed in review; they are not new
independent evidence. A flow repaired using opened test findings requires a fresh disjoint
holdout, with its code, configuration and criteria frozen before measurement.

| Date | Run | File | File SHA-256 |
|---|---|---|---|
| 2026-12-04 | DOC-1/r03 | `doc1-r03-test.sealed.json` | b36fd279142754337856160de16781e4c94263f78ca1fe4c7587ca3f3c877c07 |
| 2026-12-04 | DOC-1/r03 | `quality-v5-r03.sealed.json` | 3275013d20bc17293cc87885ff689c31012f56c48e32b9ed2063b726245d76d9 |

The first DOC-1/r03 read used `eval/reports/doc1-r03-test-2026-12-04/evaluation-models.yaml`,
with nomination recorded before access. It measured document-type-v4 (800 images) and exposed
the quality-gating problem. That dataset is now opened regression data. At measurement the
serving configuration remained r02. See the [v4 report](../../eval/results/doc1-r03-independent-test-2026-12-04.md).

The second read is the user-requested quality/routing verification, using the separate isolated
registry under `eval/reports/quality-v5-r03-holdout-2026-12-04/`. It is not a second read of v4.
The new flow was frozen at `c8871847…c2c80` before holdout creation. Metadata-only screening
excluded overlapping groups and duplicate bytes before inference; the final manifest is
`3b4559e9…ad5cc` (973 images / 102 groups), disjoint from development and earlier exposure.
The model, temperature and cutoff 0.902 are identical for both reads; none was selected or
changed using the new holdout. The worktree release configuration was aligned only after this
verification; no deployment occurred. See the [fresh report](../../eval/results/quality-v5-2026-12-04.md)
and [split audit](../../data/manifests/document-quality-v5-holdout-audit.json).
