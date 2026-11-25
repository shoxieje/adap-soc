# AML-1 r04: retrain from scratch with 3- and 5-day account windows (val, 2026-11-24)

Run `AML-1/r04` in the [experiment log](../../docs/logs/experiment-log.md). Code: branch
`lead/aml-window` at d836051 (`ekyc.risk.aml.retrain`, `ekyc.risk.aml.multiday`); intervals from
[`eval/l1/aml_retrain_ci.py`](../l1/aml_retrain_ci.py). **Test not read.**

## What was run

- Data: ibmaml-hismall-split v1, `HI-Small_Trans.csv` sha256 `b19d39f5…c5b040` (matches the
  manifest), fx-v1. Train is 1–6 Sep (6 days), val 7–8 Sep (965,524 txns, 1,036 laundering).
- Every variant fits on 3–6 Sep, the days whose 3-day window lies inside train (1,379,551 rows).
  The 5-day variant can only fit on 5–6 Sep (964,739 rows).
- Tuning never saw val: 30 random configurations of the main variant (3d + graph), each scored on
  two folds inside train (fit 3–4 Sep, check 5 Sep; fit 3–5 Sep, check 6 Sep) by recall at FAR
  0.1%, then by average precision. Best: `max_depth` 8, `min_child_weight` 10, `subsample` 0.8,
  `colsample_bytree` 1.0, `reg_lambda` 1, `max_bin` 512, `max_delta_step` 0,
  `scale_pos_weight` 1, learning rate 0.05; folds stopped at 268 and 309 rounds, so the refit uses
  1.15 × 288.5 = 332 rounds. Fold mean: recall 53.3% at FAR 0.1%, AP 0.499.
- That one configuration is refit for each variant and scored on val once.
- Colab T4 GPU (`device=cuda`, xgboost 3.4.1, pandas 3.1.1, Python 3.14): features 219 s, the
  whole run 1,026 s; intervals 1,375 s.

## Val, with paired 95% intervals

1,000 resamples of whole sending accounts (seed 20261122), every variant scored on the same draw.
Recall is at each variant's own FAR-0.1% threshold.

| Variant | Inputs | AP | Recall at FAR 0.1% | Δ recall vs 1d (r02 inputs) | Δ recall vs main |
|---|---|---|---|---|---|
| 1d (r02 inputs) | 42 | 0.573 [0.492, 0.642] | 58.2% [51.1, 64.5] | | −3.0 [−4.7, −1.3] |
| 1d + graph (r03 inputs) | 51 | 0.580 [0.503, 0.650] | 58.2% [51.0, 64.7] | 0.0 [−1.4, +1.5] | −3.0 [−4.5, −1.4] |
| 3d | 62 | 0.601 [0.522, 0.672] | 61.0% [53.2, 67.4] | +2.8 [+1.1, +4.3] | −0.2 [−1.2, +0.7] |
| **3d + graph (main)** | 71 | **0.604 [0.527, 0.676]** | **61.2% [53.4, 68.0]** | **+3.0 [+1.3, +4.7]** | |
| 3d + graph, no payment format | 62 | 0.523 [0.450, 0.586] | 52.9% [46.1, 58.8] | −5.3 [−7.6, −3.1] | −8.3 [−10.6, −5.9] |
| 5d + graph | 71 | 0.585 [0.504, 0.654] | 58.6% [51.1, 65.1] | +0.4 [−1.6, +2.3] | −2.6 [−4.2, −1.1] |

AP gaps, same order: main vs 1d (r02 inputs) +0.031 [+0.021, +0.042]; 3d vs main −0.004
[−0.008, +0.000]; no payment format vs main −0.082 [−0.098, −0.065]; 5d vs main −0.019
[−0.031, −0.008].

Recall of the 379 unpatterned laundering rows at the FAR-0.1% point: 5.5% (1d r02 inputs), 6.6%
(3d), 6.1% (main), 5.0% (no payment format), 4.7% (5d). The window does not reach them.

Earlier runs, not paired with these (other protocol: fit on all of train, early stopping and
threshold on val): r02 AP 0.517, recall 54.2%; r03 AP 0.542, recall 55.4%.

## What it says

1. **The 3-day window helps.** Against the same model with one-day inputs, under the same
   protocol and the same rows, recall at FAR 0.1% is +3.0 points and AP +0.031; both intervals
   exclude 0.
2. **The one-day graph adds nothing measurable on top.** 3d vs 3d + graph: −0.2 points
   [−1.2, +0.7].
3. **5 days is not a fair loss.** It fits on 2 days instead of 4, so the drop says "less training
   data", not "5 days is worse". Train has only 6 days.
4. **The model leans on payment format.** Without it, recall falls 8.3 points. In this synthetic
   data the format is a strong label hint; a real bank's mix would differ.
5. **The new protocol alone lifts the one-day model** (0.573 / 58.2% here against r02's 0.517 /
   54.2%). The causes are mixed (deeper trees, `scale_pos_weight` 1, fitting on 3–6 Sep, a
   tuned round count) and are not separated here.

## Limits

- The configuration was tuned on the main variant and reused, which favours the main variant a
  little.
- Val picked the variant among six, so the main variant's val numbers are slightly optimistic.
  Test stays sealed until one model is pinned.
- Replay does not yet pass the N−1 earlier days into the features, so the window cannot run in
  the demo yet (owed: `app/replay.py`, `replay/prepare.py`, `window.py`). Multi-day graph edges
  are not yet time-ordered.
- GPU trees are close to, not bit-identical with, CPU trees.

Weights: `data/weights/aml-1/r04/model.json` (not in git), sha256
`69eaeb75c28dc3663c8c99e4e6a381ed1a18f0d638417d7d9fc3d5c5328ee06b`, with `report.json`,
`tuning.json` and `val_ci.json` beside it.
