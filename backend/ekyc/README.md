# `ekyc`: the domain package

Everything the brief is about lives here. The template's `app/` package is the web layer
(routes, auth, users, DB session); it calls `ekyc.service`.

| Package | Owner | What |
|---|---|---|
| `contracts/` | Lead | Pydantic models every module shares (architecture §5) |
| `agent/` | Lead | The LLM layer: onboarding graph, investigator, guardrails, prompts |
| `checks/` | M1, M2 | Deterministic onboarding checks #1-#10 |
| `risk/` | M3 | Transactions #11, graph #12, finance tools, drift, replay |
| `policy/` | Lead | Rule table + `thresholds.yaml` -> GREEN / AMBER / RED + rule trace |
| `hitl/` | M4 | Review queue, case lifecycle, reviewer decisions |
| `audit/` | M4 | Hash-chained audit log, `verify-audit` |
| `storage/` | M4 | Encrypted image store |
| `service.py` | Lead | The one place that wires agent + checks + policy (API and batch runner both call it) |

## The boundary

LLMs only plan, ask and explain. `ekyc.agent` may import `ekyc.contracts` (except
`contracts.decision`) and itself. It reaches checks and tools only through callables the
service layer injects. The rules are import-linter contracts in `backend/pyproject.toml`,
checked by `tests/safety/test_import_boundary.py` in `make check`.
