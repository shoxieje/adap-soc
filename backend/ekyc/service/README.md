# `ekyc.service`

**Owners:** M2 (`onboarding.py`, `review.py`), M3 (`monitoring.py`).
**Contract:** Public entry points live in submodules, matching `ekyc.contracts`. The agent never imports `ekyc.service` (enforced by S-13 in `pyproject.toml`).

- `onboarding.py`: `CheckRunRecorder`, `run_check`, `run_onboarding` — runs the onboarding graph, injects checks and records runs, and applies the deterministic policy after the graph finishes. Called by both the API and `eval/run_batch.py`.
- `admission.py`: `assess_card` — upload-time generic capture quality (#14), document type/side (#13), then supported-card quality (#1). Unsupported and uncertain types skip detailed card quality. Returns only usability/support feedback. The onboarding service enforces the same prerequisites independently.
- `monitoring.py`: `AlertStore`, `c1_thresholds`, `replay_aml_windows` — replays AML windows through the pinned #12 model, applies T1, and opens alerts idempotently through the injected `AlertStore`.
- `review.py`: `record_reviewer_decision` — validates case state, writes the append-only reviewer `Decision`, and moves the `Case` to `decided`.
- `assistant.py`: `run_chat` — supplies the reviewer assistant with read-only tools, an observed LLM client and the stored conversation context.
