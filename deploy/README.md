# Deploy on AWS r6g.large

**Owner:** Lead. **Decision:** D-059. One Ubuntu ARM64 host runs the built React frontend,
FastAPI, PostgreSQL 18 + pgvector, the checks and AML workers, and CPU Triton. LLMs use an
external API. Public HTTPS comes from the named Cloudflare Tunnel `ekyc-demo`:

| Host | App |
|---|---|
| https://ekyc-test.adap.vn | Applicant |
| https://admin-ekyc-test.adap.vn | Staff |

`deploy/compose.sh` uses `compose.yml` + `compose.deploy.yml`, the Triton profile and
`deploy/.env` explicitly. It excludes the development override. The tunnel has a separate
`public` profile. No API, database or Triton ports are published on the host. R2 is optional
file/backup storage; the current app uses PostgreSQL and its encrypted local image volume.

## Host to supply

- **r6g.large**, **Ubuntu Server 24.04 LTS ARM64**, Sydney (`ap-southeast-2`).
- **80 GiB encrypted gp3 EBS**. Triton's image occupies about 18 GB unpacked. Leave room for
  builds, PostgreSQL, uploads and backups; monitor `df -h` and `docker system df`.
- Public subnet with a public IPv4 and outbound Internet for downloads, Cloudflare Tunnel
  and model APIs. Allow inbound **TCP 22 from the operator's IP only**; no inbound web, DB
  or Triton ports. Require IMDSv2. Preserve data when replacing the instance.
- Supply the host/IP, SSH username (`ubuntu`) and the local path to the SSH key. Keep the
  key outside the checkout and out of chat/logs. Configure it in `~/.ssh/config`.

Preparation and local rehearsal make no AWS, DNS or public-tunnel changes. Stopping EC2 stops
compute charges; EBS and retained IPv4 addresses can continue to incur charges.

## Prepare locally

```bash
make deploy-init       # private deploy/.env; refuses to replace existing credentials
make deploy-prepare    # hash-check pins; generate Triton 1 x 1 and six development upload canaries
make deploy-build      # ARM64 image, including the built frontend
make compose-config
```

`data/generated/triton-deploy` is separate from the local benchmark repository. Deployment
uses one API process, one checks worker, CPUs 0–1, bounded memory and rotating logs. Upload admission in the API and onboarding rechecks in the worker both call the same Triton service, and both wait for it to become healthy. These
are starting settings, not measured Graviton throughput. The AML scorer retains its documented
four-thread setting, bounded by the host/cpuset. Run training and large evals separately.

## Install and transfer when deployment is authorized

From the reviewed checkout, with `EC2_HOST` set and SSH identity configured:

```bash
ssh "ubuntu@$EC2_HOST" 'mkdir -p ~/ekyc'
git ls-files -z --cached --others --exclude-standard | \
  rsync -az --from0 --files-from=- ./ "ubuntu@$EC2_HOST:ekyc/"
ssh "ubuntu@$EC2_HOST" 'cd ~/ekyc && sudo bash deploy/bootstrap-ubuntu.sh'
# Reconnect to apply docker-group membership (this group grants root-equivalent access).
ssh "ubuntu@$EC2_HOST" 'mkdir -p ~/ekyc/data/weights ~/ekyc/data/generated ~/ekyc/data/raw'
rsync -az data/weights/ "ubuntu@$EC2_HOST:ekyc/data/weights/"
rsync -az data/generated/triton-deploy data/generated/demo-samples "ubuntu@$EC2_HOST:ekyc/data/generated/"
rsync -az data/raw/ibm-aml "ubuntu@$EC2_HOST:ekyc/data/raw/"
```

The source transfer excludes ignored secrets/data. Transfer only the listed assets, not other
raw datasets or team recordings. The AML replay needs `data/raw/ibm-aml/HI-Small_Trans.csv`.
Regenerate/retransfer the Triton repository whenever pins change. The fresh-host bootstrap
follows [Docker's Ubuntu installation](https://docs.docker.com/engine/install/ubuntu/).

On EC2:

```bash
cd ~/ekyc
make deploy-init
# Edit deploy/.env privately: FIRST_SUPERUSER, mail if used, and tunnel credential path.
# Keep LLM_PROVIDER=disabled for initial checks. Do not set FASTAPI_ENV=development.
make deploy-build
make deploy-up
make deploy-check
bash deploy/compose.sh ps
```

`deploy-up` starts PostgreSQL, runs migrations and initial admin creation through `prestart`,
then starts the API, ready Triton and workers. Named volumes persist PostgreSQL, encrypted
captures and replay cache across restarts and `down`. **Never use `down -v` or prune volumes
on the deployment.** Save `deploy/.env` securely: losing `IMAGE_STORE_KEY` loses encrypted
images and OCR fields. The initial staff password is in that private file. Mail is disabled
until a real SMTP provider is configured.

`deploy-check` checks API/frontend availability, pgvector, app/job tables, every pinned
weight hash and the complete pinned CPU Triton setup (currently nine ONNX models, including DOC-1/r03). It verifies the admission columns, API/worker model pins and policy fingerprint, and that both use Triton. It makes no LLM calls.

## Local rehearsal

Use an isolated env/project; no existing data or public connectors are touched:

```bash
python3 deploy/init_env.py data/generated/ec2-smoke.env
# Set COMPOSE_PROJECT_NAME=agentic-ekyc-ec2-smoke in that file; keep LLM_PROVIDER=disabled.
export DEPLOY_ENV=data/generated/ec2-smoke.env
make deploy-up
make deploy-check
make deploy-rehearse  # six actual upload canaries, 24 synthetic applicants, gated checks, idempotency
bash deploy/compose.sh ps
docker stats --no-stream
bash deploy/compose.sh down  # retains this rehearsal's data
unset DEPLOY_ENV
```

Rehearsal verifies front/back acceptance, wrong-side recovery, unsupported replacement, blur and blank-frame retakes through the authenticated multipart upload API, including persisted feedback and idempotent retry. The cohort then verifies the ordered gates, complete downstream checks only when admission passes, and safe early stopping when it does not.

Rehearsal is not an accuracy benchmark or an EC2 load test. Local CPU/memory differ from
Graviton2; the services share guest CPUs 0–1. No ports or tunnel connectors are public.

## Public cutover

The named tunnel and DNS already exist. `deploy/cloudflared.yml` must match `DOMAIN` and
`admin-${DOMAIN}`. Copy its credential JSON privately to `CLOUDFLARED_CREDENTIALS` on EC2.
Keep the parent directory operator-only and the file readable by the container's non-root
cloudflared user; never commit it.

Choose a fresh demo DB or restore a consistent backup if records must be retained. **Stop
the previous host's tunnel connector before starting this one:** two connectors can route
requests to different databases. Identify the previous connector's owner/process before
stopping it; preparation never does this automatically.

```bash
make deploy-check
make deploy-publish
curl -fsS https://ekyc-test.adap.vn/api/v1/utils/health-check/
curl -fsSI https://admin-ekyc-test.adap.vn
```

Test staff login and one synthetic onboarding publicly. Then configure the chosen LLM
provider/key privately and recreate services with `make deploy-up`. `LLM_DAILY_BUDGET_USD` caps the day's
spend (past it, every flow falls back). Current Compose passes Gemini credentials; this change does not add a Claude adapter. Retain deterministic fallbacks.
Record the actual AWS deployment in `docs/logs/change-log.md`; preparation is not a release.

## Backup and restore

```bash
bash deploy/backup.sh
```

The helper stops only running app/workers, dumps PostgreSQL and encrypted captures, writes
SHA-256s to `complete.json`, then restarts those services even on failure. Do not deploy or
run another backup concurrently. Use only completed backups. Copy them **off the instance**
after working sessions and before updates, and save `IMAGE_STORE_KEY` separately. A backup
on the same EBS volume does not protect against losing that volume. R2 is not configured.

Restore to a fresh private project, empty database/image volume and the original deployment
secrets (especially **IMAGE_STORE_KEY**), with matching source/model versions. Staff passwords
come from the restored database. Leave the tunnel and app/workers off:

```bash
export DEPLOY_ENV=deploy/.env  # double-check this destination
bash deploy/compose.sh up -d --wait db
# BACKUP contains database.dump, images.tar.gz and complete.json.
python3 - "$BACKUP" <<'PY'
import hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
for name, expected in json.loads((root / "complete.json").read_text()).items():
    with (root / name).open("rb") as stream:
        assert hashlib.file_digest(stream, "sha256").hexdigest() == expected, name
PY
bash deploy/compose.sh exec -T db pg_restore -U postgres --exit-on-error --no-owner -d ekyc < "$BACKUP/database.dump"
bash deploy/compose.sh run --rm --no-deps -T backend tar -xz -C /app/data/store < "$BACKUP/images.tar.gz"
make deploy-up
make deploy-check
```

Check record counts, decrypt a known synthetic capture and test staff login before publishing.
The replay cache can be regenerated from the pinned AML source. Rehearse restores on a
throwaway project first.

## Operations

```bash
bash deploy/compose.sh ps
bash deploy/compose.sh logs --tail 50 backend worker-checks worker-monitor triton
bash deploy/compose.sh --profile public logs --tail 50 cloudflared
bash deploy/compose.sh --profile public down  # retains volumes
```

Review logs privately and redact credentials/PII before sharing. Logs rotate at 3 x 10 MB per
service. Enabled services resume on reboot; explicitly stopped services stay stopped.

## Continuous deployment

Every commit on `main` whose `check` workflow passes is deployed by `.github/workflows/deploy.yml`
(D-061), one at a time, recorded as the GitHub `production` environment. It runs on the laptop
runner ([runner setup](runner/README.md)), the machine that holds the EC2 SSH key, and calls
`deploy/ship.sh <commit>`. A merge whose tree is exactly that of its pull request's passed
`check` is not checked again (`scripts/ci_tested_pr.py`): its `check` on `main` selects no job and
the deploy starts at once.

The ship script:

1. Refuses when the EC2 checkout has local changes or the commit is not a fast-forward of the
   deployed one; does nothing when EC2 already runs it.
2. Sends the new commits as a git bundle (EC2 has no GitHub credentials) and fast-forwards
   `~/ekyc`. When only Markdown changed, it stops there: the app ships no `.md` content.
3. `make deploy-build`, `deploy-up`, `deploy-check`. The tunnel keeps running.
4. When the check fails, resets the checkout to the previous commit and brings that back up.

Then the workflow checks both public hosts. Models are prepared by hand (`deploy-prepare`
needs the weights and uv, which the host does not have): a commit that changes a pinned model
fails `deploy-check` until its repository is on the host, and rolls back. A manual run of the
workflow redeploys `main`; `bash deploy/ship.sh <commit>` does the same from any checkout.

The laptop also runs PR jobs, so code from any open PR runs on the machine that holds the
deployment key. Only organisation members open PRs on this private repository; a separate
deployment runner on EC2 would remove that exposure, and needs an organisation admin to
register it.

## Benchmark on the target host

A controlled synthetic benchmark can run privately on EC2 before public cutover. Freeze the
source commit, image digest, model hashes, complete thresholds, CPU/thread settings and input
manifest before measuring. Keep DOC-1/r03 and confidence 0.902 fixed. Use development probes
for repeated performance work; an opened accuracy holdout is not a fresh blind test.

Measure the actual upload request, queue wait, worker checks and end-to-end outcome separately.
Separate cold loads from warm p50/p95, and record concurrency, throughput, failures and peak
container memory/CPU. Include onboarding alone, AML replay alone, and both concurrently on
the two shared CPUs. Label local rehearsal timings as local. Neither host location nor
confidence distributions establish model accuracy; that requires independently labelled
allowed captures and a fresh device/session holdout.

Use `eval/ops/document_admission_health.sql` for aggregate upload routing and worker-check
latency. Upload and worker populations are separate; do not add their counts or use worker
p95 as upload response time. Production alert delivery and warning budgets follow the
measured operational baseline. Record the actual deployment only after it occurs.
