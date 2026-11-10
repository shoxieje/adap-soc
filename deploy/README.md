# deploy

**Owner:** M2 (cloud VM, Docker images, CD). CI: Lead.

One cloud VM (4 vCPU / 16 GB, CPU only; provider D-013), Docker Compose, HTTPS through Traefik.
The compose files stay at the repo root, where Docker Compose finds them:

| File | Use |
|---|---|
| `compose.yml` | Shared stack: Traefik, Postgres + pgvector, Adminer, backend (serves the built frontend) |
| `compose.override.yml` | Local development, loaded automatically: ports, live reload, Mailpit, Playwright |
| `compose.deploy.yml` | The VM: HTTPS with Let's Encrypt. `docker compose -f compose.yml -f compose.deploy.yml up -d` |
| `.github/workflows/deploy-docker-compose.yml` | Manual deploy on a self-hosted runner on the VM (from the template). CD on tag: M2, W2 |

Upstream guides kept from the template: [development.md](development.md),
[docker-compose.md](docker-compose.md). Nightly evals run on the VM by cron against `main`,
not on hosted CI runners (architecture §8).
