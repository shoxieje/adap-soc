# Agentic eKYC

AI agent for KYC/eKYC and automated identity verification: a 6-week VinUni course project
(build W1 = 2026-11-16, freeze end of W5). FastAPI + React/Vite/TS + Postgres/pgvector + Docker
Compose, from `fastapi/full-stack-fastapi-template`. A LangGraph agent runs the onboarding flow
and an investigator agent explains transaction alerts. Four people, each with their own AI tool,
on branches and pull requests.

**The one idea:** LLMs only plan, ask and explain. Every number comes from deterministic code.
Every decision comes from the deterministic policy or a human reviewer.

## Read first

- [docs/product/brief.md](docs/product/brief.md): the requirement. **It wins any disagreement**
  with another doc or with code. If they disagree, say so and follow the brief.
- [docs/product/prd.md](docs/product/prd.md): what we build from it. §4 is the scope (every basic and
  advanced item of the brief), §4.4 what an exceptional result means here, §5.D the requirements.
- [docs/team/roadmap.md](docs/team/roadmap.md) and [team-roster.md](docs/team/team-roster.md): the
  dates, the scope rule (scope stays; depth is what slips) and the team of four.
- [docs/tech/architecture.md](docs/tech/architecture.md): components, the graph, contracts (§5),
  policy (§6), safety mechanisms (§7).
- [docs/tech/eval-plan.md](docs/tech/eval-plan.md): what "done" is measured by (L1, L2, L3).
- [docs/team/raci.md](docs/team/raci.md): who owns which slice.
- [backend/ekyc/README.md](backend/ekyc/README.md) and the README in the package you touch: its
  owner, what goes in it, its contract.

## The separation rule

`backend/ekyc/agent/` is the LLM layer. It may import `ekyc.contracts.*` (except
`contracts.decision`), itself and `langgraph`. It reaches checks and tools only through callables
that `ekyc/service.py` injects. It never computes a number, never writes a `Decision`, and has
no approve, reject or lock action.

This is enforced, not trusted: import-linter contracts in `backend/pyproject.toml`
(`[tool.importlinter]`), checked by `backend/tests/safety/test_import_boundary.py` inside
`make check`. The policy properties (any `hard_fail` is never GREEN, any non-`pass` never
activates, the outcome is a pure function) are `tests/safety/test_policy_properties.py`. When a
change makes either fail, the change is wrong: fix the change, not the contract.

Every LLM call has a deterministic fallback. The default client is `DisabledLLM`, and the system
must give the same outcomes with the LLM off. The model is D-009: Claude Opus for the demo and
the final checkpoint, Gemini for the nightly runs, your own choice in development. Code against
`ekyc.agent.llm.LLMClient`; a vendor SDK is imported only in its own adapter module.

## Hard rules

- **Contracts are a skeleton the team fills in.** `backend/ekyc/contracts/` and the tool schemas
  show the shapes so everyone can start; the member who builds against a model fills it in and
  changes it in their own PR. A change to a model another slice reads: say so in the PR and tell
  that owner. The import-linter contracts are not part of this: they are the separation rule and
  change only with the Lead.
- **No real citizen data.** Synthetic data, public research sets that need no application, and
  consenting team members' own recordings (D-036, `data/raw/` only) are the only sources. No real
  CCCD images, names, ID numbers or faces in code, tests, fixtures, prompts or logs.
- **No datasets, weights or large binaries in git.** They live in `data/raw/`, `data/generated/`,
  `data/weights/` (git-ignored). Commit download scripts, generators and manifests.
- **Every synthetic CCCD carries a visible "MẪU / SPECIMEN – SYNTHETIC" watermark**, on our own
  card layout, never a copy of the official design.
- **Every write is idempotent (D-039).** A route that changes state (an upload, the onboarding
  run, a reviewer decision, an alert action) takes `key: IdempotencyKey`, does its work in a
  function that does not commit, and returns `once(session, owner_id=..., scope="<area>.<action>",
  key=key, request=request_hash(...), work=...)` from `app/api/idempotency.py`. The frontend
  calls it through `sendOnce()` (`src/lib/idempotent.ts`). `tests/safety/test_idempotent_writes.py`
  fails on a write route without the key. A lock on the `user` row inside the work is `FOR NO KEY
  UPDATE`: the claim already holds the row's key-share lock, and `FOR UPDATE` deadlocks.
- **No secrets in git.** `.env` stays local; `.env.example` holds placeholders only.
- **Nothing sensitive reaches the LLM:** no images, full ID numbers, full names or addresses
  (masked ID = last 3 digits). User and OCR fields go in as typed data, never concatenated into
  instructions.
- **Commits and PRs carry no AI attribution**: no AI `Co-Authored-By` trailer, no "Generated
  with" footer, in any tool. The human who commits is the author. Enforced by
  `.claude/settings.json` (`attribution`), the commit-msg hook (`make hooks`) and CI
  (`scripts/check-no-ai-attribution.py`).

## How we work

- **Your slice, your way.** Work in the slice you own. The RACI and the roadmap set what you
  deliver and by when. The repo gives each slice a skeleton (stub modules, contract models, a
  README per package); it is a starting point, not a spec. How you build is yours: the design,
  the libraries, the file layout, the internal functions and the order. What binds is what the
  docs fix: the brief, the architecture's components and boundaries, the eval plan, the decision
  log and the hard rules above. If your approach changes something a doc states, update that doc in
  the same PR (a Proposed decision is rewritten in place; an Accepted one needs the Lead). A
  change in another slice: say so in the PR and tell that owner. Package READMEs name the owner.
- **Branches and PRs.** Branch from `main` (`<slice>/<topic>`), `make check` green, open a PR; the
  Lead reviews and squash-merges. Never push to `main`. Details: [CONTRIBUTING.md](CONTRIBUTING.md).
- **Think before coding.** State assumptions. If a request has two readings, say which you took.
  If something is unclear, name it rather than guess past it.
- **Simplest thing that works.** No option, flag, abstraction or dependency your slice does not
  need. Where the docs are silent, choose what you think best and say why in the PR.
- **Surgical.** Every changed line traces to the task. Leave unrelated code alone and mention dead
  code you pass.
- **No backward compatibility. Delete what you replace, in the same change.** No `_old`, no shim,
  no dual path, no commented-out block, no `if new … else old`. Grep the old names (types,
  functions, steps, routes, decision ids) and delete every orphan. After the change, a reader
  cannot tell there was a previous version, in code or in docs. The one exception is the
  decision log: an **Accepted** row is history and gets marked Superseded; a **Proposed** row is
  rewritten in place.
- **Verify from raw output.** No "it works" without the command output behind it.
- **Honest numbers.** Thresholds are chosen on a validation split and reported on a test split.
  Report weak results as they are.
- **Logs** (all in `docs/logs/`): a decision → `decision-log.md`; a model, prompt or threshold
  run → `experiment-log.md`; a deploy → `change-log.md`. Prompt or model changes also go in
  `docs/tech/model-prompt-registry.md`.

## Skills

Each is `.claude/skills/<name>/SKILL.md`. Claude loads them by itself; other tools read them by
path.

| When | Skill |
| --- | --- |
| Building behaviour, fixing a bug, a regression test | `tdd` |
| Something broken, failing, flaky or wrong | `diagnosing` |
| The work moves to another person, tool or session | `handoff` |

## Commands

```bash
make install                  # uv + bun dependencies; creates .env files from the examples
make hooks                    # git hooks: lint on commit, no-AI-attribution on the message, AI usage log on push
make check                    # the PR gate: ruff, mypy, ty, unit + safety tests, biome, tsc. Seconds, no Docker
make fmt                      # autofix and format backend and frontend
make eval-l3                  # L3 safety suite (built: S-13, S-14, S-2)
make eval-l1 CHECK=<name>     # one L1 benchmark (PART=val by default; test once, at the end)
make eval-l1-all              # every L1 benchmark; missing data is reported as a gap
make eval-l2 SET=<set>        # both L2 legs: applicants through the service, transaction replay
make final-checkpoint SET=<set> [PART=test]   # L1 + L2 + L3, one report in eval/reports/$(RUN)/
make test-integration         # API tests in-process, disposable Postgres only; cleans up its own project
make test-train               # model-training tests (torch, `train` group); own process, not in check
make compose-config           # validate the compose files

cd backend && uv run pytest tests/unit -k <name>   # one test
cd backend && uv run lint-imports                  # the import contracts, with the violation path
docker compose up -d db mailpit                    # local Postgres + Mailpit for `uv run fastapi dev`
bash scripts/generate-client.sh                    # regenerate frontend/src/client after an API change
cd frontend && bunx --bun shadcn@4.23.0 add <component>   # add a shadcn/ui component
```

## Gotchas

- **`make check` skips `backend/tests/integration/`.** Those are the template's API tests; they
  need Postgres and run in `make test-integration` and in CI. Put new fast tests in
  `tests/unit/` or `tests/safety/`.
- **`ekyc.contracts` re-exports nothing.** Import the submodule
  (`from ekyc.contracts.check import CheckResult`). A re-export in `__init__` would pull
  `contracts.decision` into the agent's import graph and fail S-13. The agent may annotate with
  `Decision` under `if TYPE_CHECKING:` (import-linter ignores those imports).
- **A change to `thresholds.yaml` changes `Decision.policy_version`** (it carries the thresholds
  fingerprint). Checks read thresholds from the `cfg` they are given, never from the file.
- **Anything that imports `app.main` needs `.env`** (`app/core/config.py` reads `../.env`). This
  includes the `generate-frontend-sdk` pre-commit hook.
- **Python 3.14:** ruff formats `except (A, B):` as `except A, B:` (PEP 758). That is valid.
- **Frontend:** `src/client/` and `src/routeTree.gen.ts` are generated; never edit them. shadcn
  components in `src/components/ui/` import `cn` from the `cn` package, and biome skips that
  folder. `bun run build` writes to `backend/app/frontend/` (served by FastAPI, git-ignored).
