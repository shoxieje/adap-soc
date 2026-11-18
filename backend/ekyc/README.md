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
| `checks/` | M1 (#1-#7, #9), M2 (#8, #10) | Deterministic onboarding checks #1-#10 |
| `eval/` | M3 (onboarding batch runner: M2) | The shared L1 metrics harness: operating points and bootstrap intervals (eval-plan §1.1) |
| `risk/` | M3 | AML detector #12 (live), fraud detector #11 (offline), finance tools, drift, replay |
| `policy/` | M2 | Rule table + `thresholds.yaml` -> GREEN / AMBER / RED + rule trace |
| `hitl/` | M2 | Review queue, case lifecycle, reviewer decisions |
| `audit/` | M2 | Hash-chained audit log, `verify-audit` |
| `capture/` | Lead | Receiving the wizard's uploads: card sides, the liveness challenge and clip (D-033, D-035) |
| `storage/` | Lead | Encrypted image store; `load_card` / `load_liveness` for the checks |
| `weights.py` | Lead | `weights_dir()`: where trained model weights live (D-038) |
| `service.py` | M2 | The one place that wires agent + checks + policy (API and batch runner both call it) |

## The boundary

LLMs only plan, ask and explain. `ekyc.agent` may import `ekyc.contracts` (except
`contracts.decision`) and itself. It reaches checks and tools only through callables the
service layer injects. The rules are import-linter contracts in `backend/pyproject.toml`,
checked by `tests/safety/test_import_boundary.py` in `make check`.

The W1 onboarding graph accepts a checkpointer from `ekyc.service`; `eval/run_batch.py` wires a
Postgres checkpointer for runs, while unit tests use an in-memory saver. The SQLModel records for
`Case`, `AuditEvent`, and `ApplicantProfile` are migrated with Alembic.
