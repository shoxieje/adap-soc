# Contributing

Four people, one repo, branches and pull requests. The rules every AI coding tool follows are in
[AGENTS.md](AGENTS.md); they apply to humans too.

## Set up (once)

Needs: [uv](https://docs.astral.sh/uv/), [Bun](https://bun.sh/) 1.3+, Docker (only for the
database and the full stack). uv installs Python 3.14 by itself. On macOS, also
`brew install libomp`: XGBoost (#12) does not import without it.

```bash
make install   # backend + frontend dependencies; creates .env and frontend/.env from the examples
make hooks     # git hooks: lint on commit, the no-AI-attribution check on the message, the AI usage log on push
make check     # must pass before every push
```

Then put your own `AI_LOG_API_KEY` in `.env` (see [AI usage log](#ai-usage-log)).

Run the app locally (details in [deploy/development.md](deploy/development.md)):

```bash
docker compose up -d db mailpit
cd backend && uv run bash scripts/prestart.sh && uv run fastapi dev   # API on :8000
bun run dev                                                           # frontend on :5173
```

## AI usage log

The course grades the AI usage log (Demo Day deliverable #4). Every prompt you type in Claude Code,
Cursor, Codex CLI, Gemini CLI, Copilot or Antigravity is appended to `.ai-log/session.jsonl` by the
hook config of that tool in this repo (`.claude/`, `.cursor/`, `.codex/`, `.gemini/`,
`.github/hooks/`, `.agents/`). On `git push`, the pre-push hook from `make hooks` sends the file to
the course server and moves it to `.ai-log/archive/`. A failed send keeps the log for the next
push and never blocks the push.

- **Your key.** Create your own key at <https://phoenix.note.transformerlabs.ai/api-keys> and set
  `AI_LOG_API_KEY` in `.env`. The key decides whose team a log counts for; the placeholder counts
  for nobody.
- **What is sent.** Each typed prompt (first 1000 characters), the tool, model, branch, commit
  and your `git config user.email`. `.ai-log/session.jsonl` shows exactly what the next push sends.
- **Web tools** (ChatGPT, Gemini web, claude.ai) have no hook. Log them by hand:
  `bash scripts/_pyrun.sh scripts/log_manual.py --tool chatgpt --prompt "what you asked"`.
- **Prompts leave your machine.** The hard rules hold for prompts too: no real citizen data, names,
  ID numbers or faces.

The scripts in `scripts/` (`log_hook.py`, `submit_log.py`, `log_manual.py`, `log_antigravity.py`,
`_pyrun.*`, `setup_hooks.*`) and the hook configs come from the course template. Two changes:
`submit_log.py` reads `AI_LOG_*` from `.env` itself, because the hook runs on the system `python3`
without python-dotenv; and the Claude Code hook sits in our `.claude/settings.json` and runs from
`$CLAUDE_PROJECT_DIR`, so a session started in a subfolder still logs to the root `.ai-log/`.

## Work

1. Branch from `main`: `<slice>/<short-topic>`, e.g. `m2/face-match-threshold`.
2. Stay in your slice (`docs/team/raci.md`). The stubs, contract models, package READMEs and
   roadmap tasks are a skeleton. The RACI and roadmap set what you deliver and by when; inside
   your slice, build it the way you think best, as long as it
   agrees with the docs (brief, architecture, eval plan, decision log, AGENTS.md hard rules). When
   your approach changes what a doc says, update the doc in the same PR. A change in someone
   else's slice: say so in the PR and tell that owner.
3. `make check` green, then open a PR. CI runs `make check`, the template's integration tests and
   the attribution check. The Lead reviews and merges every PR.
4. Squash-merge. Delete the branch.

## Train a model

For the trained models: FRG-1 (#4, M1), TXN-1 (#11) and AML-1 (#12), and the benchmark-only
models TXN-1b (#11b, IEEE-CIS) and AML-1b (#12b, Elliptic) (M3). Datasets and splits:
`docs/tech/data.md`. Model ids: `docs/tech/model-prompt-registry.md`.

**Fixed** (D-038). Whatever way you train, these hold:

- Only the frozen split in `data/manifests/`. Fit on train; choose early stopping and the
  operating point on validation; read test once, in L1, for the run you serve.
- Training and serving use the same feature code, never a copy. Any sampling in it is seeded.
- A format that loads without executing code: no pickle, joblib or `torch.save`.
- Each run in `data/weights/<model-id>/<run>/`, never overwritten, with a `manifest.json` that is
  enough to rerun it (git SHA, split version, seed, library versions, hardware, features,
  validation metrics, operating point, the model file's SHA-256). Weights never go in git; share
  them so the Lead can fetch the served run to the host.
- A served model is pinned by run and SHA-256 in a PR and in the registry's Active run column. A
  missing, unreadable or mismatched file gives status `error`, never a pass.
- Every run is an experiment-log row, Run ID `<model-id>/<run>`.

**A way that works.** The steps below meet all of the above. Use them, or your own way.

1. **Write the script in the check's package:** `ekyc/checks/document/train.py` (FRG-1),
   `ekyc/risk/txn/train.py` (TXN-1), `ekyc/risk/aml/train.py` (AML-1). Import the feature code
   from the check, never a copy, so training and serving compute the same features. No check
   serves the benchmark-only models, so they get their own script next to it:
   `risk/txn/train_ieeecis.py`, `risk/aml/train_elliptic.py`. A library only training needs goes
   in the `train` dependency group (`uv add --group train <pkg>`).
2. **Load the frozen split** from `data/manifests/` (`ibmaml-hismall-split v1`,
   `paysim-split v1`, `forgery-split v1`, …). Never re-split. Fit on train; choose early
   stopping and the operating point on validation. Never read test. Compare runs on validation
   only; run L1 on test (`make eval-l1`) once, for the run you pin.
3. **Fix the seeds.** One `SEED` constant in the script, passed to `random`, NumPy, XGBoost
   `random_state` and `torch.manual_seed`. Any sampling in the feature code (e.g. AML
   neighbourhoods) uses a fixed seed defined in the feature module, so serving computes the same
   features as training. On GPU (#4):
   - set `CUBLAS_WORKSPACE_CONFIG=:4096:8` before importing torch
   - `torch.use_deterministic_algorithms(True, warn_only=True)`: the adaptive pooling in
     EfficientNet / MobileNetV3 has no deterministic CUDA backward, so the strict setting crashes
   - `torch.backends.cudnn.benchmark = False`
   - give the `DataLoader` a seeded `generator` and a `worker_init_fn`

   GPU reruns can still differ slightly; the manifest records the hardware.
4. **Run it:** `cd backend && uv run --group train python -m ekyc.risk.aml.train`. XGBoost runs
   on a laptop CPU. For #4 on Colab or Kaggle: clone with a GitHub token (the repo is private),
   `pip install uv`, run the same module, and upload the data to the session's storage. Never put
   a dataset in a public Kaggle dataset or notebook.
5. **Save to `data/weights/<model-id>/<run>/`** (`r01`, `r02`, …). Never overwrite a run folder.
   - XGBoost: `booster[: booster.best_iteration + 1].save_model("model.json")`. With early
     stopping the booster keeps the rounds after the best one; the slice saves the model you
     validated.
   - torch: `safetensors.torch.save_file(model.state_dict(), "model.safetensors")`. No
     `torch.save`, no pickle.
   - `manifest.json`: git SHA, split version, seed, library versions, hardware, the feature list
     (#4: the architecture, input size and normalisation), `fx_v1` hash (AML-1), validation
     metrics, the operating point chosen on validation, and the SHA-256 of the model file.
6. **Upload the run** as a release on our private GitHub repo, one release per run, tag
   `weights-<model-id>-<run>`:
   `gh release create weights-AML-1-r01 --title "AML-1/r01" --notes-file manifest.json data/weights/AML-1/r01/*`.
   Anyone fetches it with `gh release download weights-AML-1-r01 -D data/weights/AML-1/r01`.
   Never commit the files, and never re-upload with `--clobber`: a new model is a new run.
7. **Log it:** one row in `docs/logs/experiment-log.md`, Run ID `AML-1/r01`.
8. **To serve it** (FRG-1, AML-1; TXN-1 in L1), open a PR that:
   - pins the run and its hash in the subpackage `__init__.py`:
     `AML_DETECTOR = AmlDetector(run="AML-1/r01", sha256="…")`. The constructor loads nothing.
     The check loads the model on its first `run()` from `weights_dir() / <run>`
     (`ekyc/weights.py`: `$WEIGHTS_DIR`, else `data/weights/` at the repo root) and returns status `error` if the file is missing,
     unreadable or has another hash. Every `CheckResult` it returns has `model_version` = the run.
   - sets the threshold. Live checks (#4 `forgery` with its `hard_threshold`, #12 `aml`): in
     `ekyc/policy/thresholds.yaml`, which changes `Decision.policy_version` and needs its own
     experiment-log row. L1-only models (TXN-1, TXN-1b, AML-1b): in the L1 run config. The
     manifest's operating point is a record; the check reads its threshold from `cfg`.
   - puts the run in the model's "Active run" cell in the registry. It merges when L3 is 100%
     green and L1 matches or beats the active run (registry change rules).

   At serving the model runs on CPU, loaded once: XGBoost as is; torch with `model.eval()`,
   `torch.inference_mode()` and a fixed `torch.set_num_threads`, so the same input gives the same
   score. The Lead downloads the pinned run to the deploy host the same way.

## Laptop CI runner

The private repo uses Phoenix self-hosted runners. The laptop runs the explicitly selected macOS ARM64 runner
in the foreground only when CI needs it; setup and operations are in [deploy/runner/README.md](deploy/runner/README.md).
CI selects affected checks, caches dependencies and starts only a disposable PostgreSQL for
API tests. Every commit on `main` whose check passes deploys itself to EC2 from the laptop runner
(`.github/workflows/deploy.yml`, `deploy/ship.sh`, D-061); a failed verification rolls back. A
merge whose tree already passed on its pull request is not checked again on `main`.
