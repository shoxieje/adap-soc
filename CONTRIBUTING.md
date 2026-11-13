# Contributing

Four people, one repo, branches and pull requests. The rules every AI coding tool follows are in
[AGENTS.md](AGENTS.md); they apply to humans too.

## Set up (once)

Needs: [uv](https://docs.astral.sh/uv/), [Bun](https://bun.sh/) 1.3+, Docker (only for the
database and the full stack). uv installs Python 3.14 by itself.

```bash
make install   # backend + frontend dependencies; creates .env and frontend/.env from the examples
make hooks     # git hooks: lint on commit, and the no-AI-attribution check on the message
make check     # must pass before every push
```

Run the app locally (details in [deploy/development.md](deploy/development.md)):

```bash
docker compose up -d db mailpit
cd backend && uv run bash scripts/prestart.sh && uv run fastapi dev   # API on :8000
bun run dev                                                           # frontend on :5173
```

## Work

1. Branch from `main`: `<slice>/<short-topic>`, e.g. `m2/face-match-threshold`.
2. Stay in your slice (`docs/team/raci.md`). A change in someone else's slice: say so in the PR and
   tell that owner.
3. `make check` green, then open a PR. CI runs `make check`, the template's integration tests and
   the attribution check. The Lead reviews and merges every PR.
4. Squash-merge. Delete the branch.
