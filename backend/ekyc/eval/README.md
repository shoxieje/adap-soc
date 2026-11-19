# ekyc/eval: the shared L1 metrics harness

**Owner:** M3 for the L1 metrics harness; M2 owns the L2 onboarding runner in `batch.py`. Every L1
benchmark (M1's #4-#7, M3's #11, #12) and the L2 transaction leg report their numbers through
`metrics.py`, so one definition holds everywhere (eval-plan §1.1, §2).

| Function | What |
|---|---|
| `at_threshold(y_true, score, threshold, direction)` | Flag by `status_from_score`'s rule; recall, false-alarm rate, precision and the counts |
| `false_alarm_rate_at_recall(y_true, score, recall, direction)` | The strictest threshold that still catches `recall` of the positives |
| `recall_at_false_alarm_rate(y_true, score, false_alarm_rate, direction)` | The loosest threshold whose false-alarm rate stays within the budget |
| `bootstrap_ci(metric, y_true, score, seed=..., groups=...)` | Percentile bootstrap, 1,000 resamples, 95% by default; stratified by class. Pass `groups` (account, laundering pattern, face identity) when rows are not independent: whole groups are resampled |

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

## W1 onboarding batch runner

From `backend/`, run explicit synthetic case ids against the same `ekyc.service` path used by the
API. It initializes a Postgres checkpointer, uses the case id as the thread id, and emits JSON
outcomes; reviewer decisions are not simulated.

```console
uv run python ..\eval\run_batch.py --case-id synthetic-case-1 --case-id synthetic-case-2
```

The runner currently uses stub checks. Dataset loading, the case ledger, and report generation
remain later L2 work.
