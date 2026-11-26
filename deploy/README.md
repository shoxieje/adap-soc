# deploy

**Owner:** Lead (deploy host, Cloudflare Tunnel, Docker images, CI).

One host, the Lead's machine (CPU serving; D-013), Docker Compose. Deployed in W5, for the rehearsal
and the demo; until then the stack runs locally. The public HTTPS URLs come from the named
Cloudflare Tunnel `ekyc-demo` (id `cc0d1471-d275-4426-b2db-cdf508df0635`); Cloudflare terminates
TLS with its `*.adap.vn` certificate, so no port is opened on the host. Both hosts are one level
deep and route to the same backend, which serves the built frontend; the frontend picks the app
from the host (D-037):

| Host | App |
|---|---|
| https://ekyc-test.adap.vn | Applicant (sign-up, login, onboarding) |
| https://admin-ekyc-test.adap.vn | Staff (login, review queue, users for admins) |

The compose files stay at the repo root, where Docker Compose finds them:

| File | Use |
|---|---|
| `compose.yml` | Shared stack: Traefik, Postgres + pgvector, Adminer, backend (serves the built frontend), workers |
| `compose.override.yml` | Local development, loaded automatically: ports, live reload, Mailpit, Playwright |
| `compose.deploy.yml` | The host: the stack behind a `cloudflared` service. Traefik and Adminer do not run, and no port is published (no public DB UI) |
| `deploy/cloudflared.yml` | The tunnel's ingress: both hostnames to `http://backend:8000`. No secrets |
| `.github/workflows/deploy-docker-compose.yml` | Manual deploy on a self-hosted runner on the host (from the template) |

## Run it

The tunnel credentials JSON (`~/.cloudflared/<tunnel-id>.json`, written by
`cloudflared tunnel create ekyc-demo`) stays outside git and is mounted read-only. In `.env` on the
host set `DOMAIN=ekyc-test.adap.vn` (the staff host is `admin-${DOMAIN}`), `CLOUDFLARED_CREDENTIALS`
to the JSON's absolute path, no `FASTAPI_ENV`, and real values for `SECRET_KEY`,
`FIRST_SUPERUSER_PASSWORD`, `POSTGRES_PASSWORD` and `IMAGE_STORE_KEY` (the backend refuses
`changethis` outside development).

```bash
docker compose -f compose.yml -f compose.deploy.yml up -d --build   # start
docker compose -f compose.yml -f compose.deploy.yml logs -f cloudflared
docker compose -f compose.yml -f compose.deploy.yml down            # stop (volumes kept)
```

The tunnel can also run on the host against a backend already listening on `localhost:8000`: copy
`deploy/cloudflared.yml` with `service: http://localhost:8000` and the credentials path, then
`cloudflared tunnel --config <copy> run ekyc-demo`; stop it with Ctrl-C or `kill`. Check a deploy:

```bash
curl -s https://ekyc-test.adap.vn/api/v1/utils/health-check/        # true
curl -sI https://admin-ekyc-test.adap.vn                            # HTTP/2 200
```

Upstream guides kept from the template: [development.md](development.md),
[docker-compose.md](docker-compose.md). Nightly evals run on the host by cron against `main`,
not on hosted CI runners (architecture §8).
