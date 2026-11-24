# risk/tools: finance tools

**Owner** is M3. The tools take typed `Transaction` rows (from replay's `DayFrames`, raw data-day
timestamps, transaction fields only) and a `FinanceWindow` for `[start, min(end, as_of))`. They are
not wired to the investigator yet: that PR binds `as_of` to the alert close and chooses the window,
so the model never picks `as_of`, `start` or `limit`. Postgres `alert` holds flagged IDs and SHAP
evidence. Inputs and results are the frozen models in `ekyc/contracts/finance.py`.

Each result cites the effective window, the queried account and the count of evidence rows. A
window is all naive or all timezone-aware; mixing the two is an error, never a silent comparison.

`paid_by` and `amount_totals` use each leg's own currency and exact Decimal sums. Means use 28
significant digits. `amount_totals(..., usd_estimate=True)` adds a `UsdEstimate` (D-049): the same
statistics in US Dollars at the fixed `fx_v1` rates, marked as an estimate, with the rates used and
the table hash. It sits next to the per-currency figures and never replaces them.

`related_accounts` gives directed paths of one or two hops, ordered by hop count then account IDs,
at most `limit` (1 to 200). `total_paths` and `truncated` say when more exist, so a hub account's
cut list never reads as complete. Shared legs count once in the source.
