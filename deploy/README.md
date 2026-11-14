# deploy

**Owner:** Lead (deploy host, Cloudflare Tunnel, Docker images, CI).

One host, the Lead's machine (CPU serving; D-013), Docker Compose. Deployed in W5, for the rehearsal
and the demo; until then the stack runs locally. The public HTTPS URL is a named
Cloudflare Tunnel (`cloudflared`) on a one-level subdomain of the team's domain (`DOMAIN` in `.env`);
Cloudflare terminates TLS, so no port is opened on the host. The staff app is a second public
hostname on the same tunnel, `admin-<name>` (one level deep, D-037), routed to the same service.
The compose files stay at the repo root, where Docker Compose finds them:

| File | Use |
|---|---|
| `compose.yml` | Shared stack: Traefik, Postgres + pgvector, Adminer, backend (serves the built frontend) |
| `compose.override.yml` | Local development, loaded automatically: ports, live reload, Mailpit, Playwright |
| `compose.deploy.yml` | The host: the stack behind `cloudflared` (the tunnel service replaces Traefik's Let's Encrypt setup in the W5 deploy). `docker compose -f compose.yml -f compose.deploy.yml up -d` |
| `.github/workflows/deploy-docker-compose.yml` | Manual deploy on a self-hosted runner on the host (from the template) |

Upstream guides kept from the template: [development.md](development.md),
[docker-compose.md](docker-compose.md). Nightly evals run on the host by cron against `main`,
not on hosted CI runners (architecture §8).
