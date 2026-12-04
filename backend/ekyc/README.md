# `ekyc`: the domain package

Everything the brief is about lives here. The template's `app/` package is the web layer
(routes, auth, users, DB session); it calls `ekyc.service`.

Each package's stubs and README are a skeleton. Its owner shapes the inside as they see fit
(design, libraries, files, internal functions), keeping the docs and the boundary below. What
another slice reads (the package's **Contract** line, the models in `contracts/`) changes in the
owner's PR, with that slice told.

| Package | Owner | What |
|---|---|---|
| `contracts/` | The slice that builds against each model; Lead (final say) | Pydantic models every module shares (architecture §5) |
| `agent/` | M2 (investigator: M3) | The LLM layer: onboarding graph, investigator, guardrails, prompts |
| `checks/` | M1 (#1-#7, #9, #13), M2 (#8, #10) | Deterministic onboarding checks #1-#10 and #13 document family/side |
| `eval/` | M3 | The shared L1 metrics harness: operating points and bootstrap intervals (eval-plan §1.1) |
| `risk/` | M3 | AML detector #12 (live), fraud detector #11 (offline), finance tools, drift, replay |
| `policy/` | M2 | Rule table + `thresholds.yaml` -> GREEN / AMBER / RED + rule trace |
| `hitl/` | M2 | Review queue, case lifecycle, reviewer decisions |
| `audit/` | M2 | Hash-chained audit log, `verify-audit` |
| `capture/` | Lead | Receiving the wizard's uploads: card sides, the liveness challenge and clip (D-033, D-035) |
| `storage/` | Lead | Encrypted image store; `load_card` / `load_liveness` for the checks |
| `io.py` | Lead | Streaming `file_sha256` and atomic `write_once` for frozen artifacts |
| `observe.py` | Lead | `observe(event)`: one timed, traced JSON log line per unit of work (a check, a #12 window, an LLM call, a job); ids and counts only, never field values or prompts; an `llm.call` adds model, tokens and cost. Under `collecting_spans` each block is also a nested span; `app/traces.py` stores a run's spans as one trace |
| `registry.py` / `models.yaml` | Lead | Every active model and its non-serving candidate run/file hashes (D-038); `read_sealed()`: a sealed test result, for the active run only, each read logged in `docs/logs/test-reads.md` |
| `weights.py` | Lead | `weights_dir()`: where trained model weights live (D-038) |
| `service/` | M2 / M3 | Service flows (`onboarding`, `monitoring`, `review`) wiring agent, checks, risk, HITL, audit and policy (API and batch runner call it) |

## The boundary

LLMs only plan, ask and explain. `ekyc.agent` may import `ekyc.contracts` (except
`contracts.decision`) and itself. It reaches checks and tools only through callables the
service layer injects. The rules are import-linter contracts in `backend/pyproject.toml`,
checked by `tests/safety/test_import_boundary.py` in `make check`.
