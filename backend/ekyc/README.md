# `ekyc`: the domain package

Everything the brief is about lives here. The template's `app/` package is the web layer
(routes, auth, users, DB session); it calls `ekyc.service`.

| Package | Owner | What |
|---|---|---|
| `contracts/` | Lead (final say), M2 | Pydantic models every module shares (architecture §5) |
| `agent/` | M2 (investigator: M3) | The LLM layer: onboarding graph, investigator, guardrails, prompts |
| `checks/` | M1 (#1-#7, #9), M2 (#8, #10) | Deterministic onboarding checks #1-#10 |
| `risk/` | M3 | AML detector #12 (live), fraud detector #11 (offline), finance tools, drift, replay |
| `policy/` | M2 | Rule table + `thresholds.yaml` -> GREEN / AMBER / RED + rule trace |
| `hitl/` | M2 | Review queue, case lifecycle, reviewer decisions |
| `audit/` | M2 | Hash-chained audit log, `verify-audit` |
| `storage/` | Lead | Encrypted image store |
| `weights.py` | Lead | `weights_dir()`: where trained model weights live (D-038) |
| `service.py` | M2 | The one place that wires agent + checks + policy (API and batch runner both call it) |

## The boundary

LLMs only plan, ask and explain. `ekyc.agent` may import `ekyc.contracts` (except
`contracts.decision`) and itself. It reaches checks and tools only through callables the
service layer injects. The rules are import-linter contracts in `backend/pyproject.toml`,
checked by `tests/safety/test_import_boundary.py` in `make check`.
