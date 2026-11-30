# `ekyc.service`

**Owners:** M2 (`onboarding.py`, `review.py`), M3 (`monitoring.py`).
**Contract:** Public entry points live in submodules (`ekyc.service.onboarding`, `ekyc.service.monitoring`, `ekyc.service.review`), matching `ekyc.contracts`: no re-exports in `__init__.py`. The agent never imports `ekyc.service` (enforced by S-13 in `pyproject.toml`).

- `onboarding.py`: `CheckRunRecorder`, `run_check`, `run_onboarding` — runs the onboarding graph, injects checks and records runs, and applies the deterministic policy after the graph finishes. Called by both the API and `eval/run_batch.py`. Each run logs one `onboarding.run` event with end-to-end latency and `prepare`, `agent` and `policy` stage timings under the same trace as its check, planner and LLM events.
- `monitoring.py`: `AlertStore`, `c1_thresholds`, `replay_aml_windows` — replays AML windows through the pinned #12 model, applies T1, and opens alerts idempotently through the injected `AlertStore`.
- `review.py`: `record_reviewer_decision` — validates case state, writes the append-only reviewer `Decision`, and moves the `Case` to `decided`.
