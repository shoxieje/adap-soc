# risk/aml: #12 AML detector

**Owner:** M3. The live transaction model and the top priority in transaction monitoring.
Per-account graph features per time window on IBM AML HI-Small (pandas group-bys; a NumPy CSR
account graph for sampled neighbourhoods and cycles) + velocity rules (`rules.py`, binary features that also show up as
evidence on the alert) -> XGBoost + TreeSHAP. Amount features use the fixed FX table `fx_v1`
(data.md §5). Elliptic benchmark (#12b, L1 only). Training: `train.py` (AML-1), `train_elliptic.py` (AML-1b) (D-038, CONTRIBUTING "Train a model").
Data: `data.py` reads `HI-Small_Trans.csv` (`load_hismall`: `txn_id` = source row index, accounts as
`<bank>/<account>`) and cuts it by the frozen split (`load_manifest`, then `rows_in`, which fails on a
frame that is not the frozen file); `python -m ekyc.risk.aml.split --write` froze
`data/manifests/ibmaml-hismall-split-v1.json` and refuses to overwrite it.
Features: `features.py` (`window_features`: per transaction, its sending and receiving account's
degree, fan-in/out, counterparties, transactions, currencies, cross-currency share and the sum,
mean and max in US Dollars of what it sent and received over its 24 h window, computed at the
window's close, D-040, the distinct payment formats it used (`n_payment_formats`), plus the transaction's own `amount_usd_equiv` and `payment_format` as seven 0 / 1 columns (`PAYMENT_FORMATS`); `window_features(df, usd)`
takes `usd_amounts(df, load_fx())`, the US Dollar paid and received per row, which the caller computes once). Training and replay call it, never a copy.
FX: `fx.py` derives `fx_v1` from the train part (`python -m ekyc.risk.aml.fx --write`, write-once,
refused unless every row agrees with one rate per currency within rounding plus 0.01%) into
`data/manifests/fx-v1.json`; `load_fx` reads it, `fx_sha256` is its hash for the run manifest, and
`usd_equiv` turns amounts into US Dollar floats for features and `usd_amounts(df, fx)` does it once for a frame, paid and received (an unknown currency raises, an unused category included).
Velocity rules: `rules.py` (`velocity_rules`: `RAPID_FAN_OUT`, `RAPID_FAN_IN`, `BURST_OUT`,
`PASS_THROUGH` as 0 / 1 per transaction, per account per clock hour, D-041; `PASS_THROUGH` is by the
US Dollar ratio sent on / received, summed in whole cents so the edge of the band does not depend on row order, and `velocity_rules(df, usd)` takes the same `usd_amounts` as `window_features`; `rule_hits`: the
codes an alert's transactions hit, for `Alert.velocity_rule_hits`). Minimums are constants in
`rules.py`.
Graph: `graph.py` (`build_graph`: one edge per ordered pair of accounts in `[end - lookback_days,
end)`, NumPy CSR; `k_hop` and `on_short_cycle` with at most `cap` seeded neighbour samples per node;
D-042: cap 50). Graph features: `graph_features.py` (`graph_features(df)`, nine integer columns per transaction, `GRAPH_FEATURES`): per side (`from_` / `to_`) `reach_in2` / `reach_out2` (distinct accounts within two edges in / out), `via_in` / `via_out` (the most intermediaries any one account has on its two-edge paths: 1 on a chain, k on a scatter-gather), and `cycle_len` (2 to 4: the shortest cycle through the transaction's own pair of accounts, 0 if none). Each day's graph (lookback 1) is built from that day's rows alone, as `window_features` does (D-040), so a cycle over several days is not seen: nothing from another day, the label or the row order, so whole file and one window give the same numbers; two-edge paths follow at most 50 neighbours per account (`graph.capped_csr`), so a hub's counts are lower bounds. A model takes them only if its file says so: `inputs(part, fx, graph=True)` gives the `GRAPH_MODEL_INPUTS` (the 42 plus these 9), `AmlModel.names` / `uses_graph` read the model's own list, and `train.py --graph` fits such a model; with `graph` off nothing changes (r02 keeps its 42 columns). The replay (`window.py`), the L1 run (`l1_run.py`) and the drift baseline (`monitoring.py`) call `inputs(..., graph=model.uses_graph)`, so a pinned graph model is served with the columns it was trained on.
Model (AML-1, v0): `train.py` (`python -m ekyc.risk.aml.train [--spw-power 0.5]`; inputs: `model.inputs` = the 38 `window_features` columns plus the 4 `velocity_rules` columns, 42 in all, `MODEL_INPUTS`; training and replay both call it) fits XGBoost on the train part, stops early on the val `aucpr`, and sets the operating point on val: the lowest score flagging at most 0.1% of legitimate transactions (`operating_point`, ties never split). It selects only train and val, never test (D-038). `run` writes `data/weights/aml-1/<run>/` (`model.json`, `manifest.json`), never over an old run. `model.py` (`pinned(run, sha256)`, the shared `PinnedModel` of `checks/pinned.py`) loads only the pinned file: a missing, different or unreadable file raises `CheckFailure` (`MODEL_MISSING`, `MODEL_HASH_MISMATCH`, `MODEL_UNREADABLE`), which `replay.config.load_model` turns into a `CheckResult` with status `error`, timed like any check. `score` is the probability; `top_contributions` are XGBoost's own TreeSHAP (`pred_contribs`, log-odds) as `contracts.alert.FeatureContribution`, rounded to 6 decimals, equal sizes in input order; the `value` of an amount in US Dollars (`*_usd_equiv`) is `None`, its `shap` stays, so the investigator never sees a converted amount (data.md §5). The scorer takes a feature frame; the replay job wires `AML_DETECTOR.run` to it.
**Contract:** `AML_DETECTOR.run()` -> `CheckResult` (`higher_is_riskier`).

Reviewer words: `labels.py` (a reason code, a Vietnamese label and a sentence for each of the 42 model inputs and the 9 graph ones; money stays hidden) and `reasons.py` (`reasons()`: an alert's explanation and rule hits -> the reviewer's reasons, rules first, SHAP terms merged by code). Fixed text, no LLM. See data.md §5.

L1 on the validation part (owner: M3), run through `eval/l1/aml.py` (`l1_run.py`): the pinned model against B1 at B1's own recall, 95% bootstrap by sending account, one draw of rows per resample so the numbers are paired. `l1_data.py` (one part of the CSV, B1 on a part, average precision, the pattern of each row from `HI-Small_Patterns.txt`), `l1_boot.py` (the resample and the interval), `l1.py` (the numbers), `l1_extras.py` (alerts per 10,000 by account and day, recall per pattern), `l1_report.py` (the Vietnamese report). Never reads the test part, which opens only through `ekyc.registry.read_sealed`.
