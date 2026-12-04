# ekyc/eval: the shared L1 metrics harness

**Owner:** M3 (`batch.py`: M2). Built: `metrics.py`, and `batch.py`, the L2 onboarding runner (`run_batch`: case ids through the injected onboarding service and checkpointer, one outcome each; run by `eval/run_batch.py`). Every L1 benchmark (M1's #4-#7, M3's #11, #12) and the L2
transaction leg (M2's batch runner) report their numbers through it, so one definition holds
everywhere (eval-plan §1.1, §2).

| Function | What |
|---|---|
| `at_threshold(y_true, score, threshold, direction)` | Flag by `status_from_score`'s rule; recall, false-alarm rate, precision and the counts |
| `false_alarm_rate_at_recall(y_true, score, recall, direction)` | The strictest threshold that still catches `recall` of the positives |
| `recall_at_false_alarm_rate(y_true, score, false_alarm_rate, direction)` | The loosest threshold whose false-alarm rate stays within the budget |
| `bootstrap_ci(metric, y_true, score, seed=..., groups=...)` | Percentile bootstrap, 1,000 resamples, 95% by default; stratified by class. Pass `groups` (account, laundering pattern, face identity) when rows are not independent: whole groups are resampled |
| `bootstrap_document_rows(groups, seed=..., resamples=...)` | Unstratified whole-document draws for multiclass document/quality cohorts; every capture of a selected document stays together |
| `bootstrap_rows(y, groups, seed=..., resamples=...)` | The row indices of each stratified, grouped draw `bootstrap_ci` makes. For several numbers on one draw (paired numbers, the L1 #12 harness) |

**Contract:** `direction` is the check's `CheckThreshold.direction` (default
`higher_is_riskier`) and a row is flagged exactly as `status_from_score` fails it: score >=
threshold when riskier, score < threshold when safer. Pass the raw score, never a flipped one;
the threshold that comes back goes into `thresholds.yaml` as is. The false-alarm rate is flagged
legitimate / legitimate. `y_true` is 0/1 (int or bool), `score` is finite, both are 1-d and need
both classes. An unknown `direction` or a NaN threshold raises `ValueError`. A rate that times the row count lands within float error of a whole count is
that count (`0.29` of 100 allows 29 alarms; `k / n` of n rows is k). The threshold is `inf`
when nothing (riskier) or everything (safer) is flagged. Pure functions of their inputs: no
file, no dataset, no model. Lives under
`backend/ekyc/` so `make check` (ruff, mypy, ty, pytest) covers it; the scripts under `eval/`
import it as `ekyc.eval.metrics`.
