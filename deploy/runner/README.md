# On-demand laptop CI runner

Owner: Lead. The laptop runs GitHub Actions directly on macOS ARM64, only when CI needs it.
The initial runner must be **2.336.0**, named **`team-163-shoxieje`**, labelled **`team-163`**.
Do not install a background service or an automatic startup item. It runs as the logged-in
macOS user, with that account's filesystem access, as described by the Phoenix access notice.

Install outside the checkout, at `~/actions-runner`, from the official release:

```bash
mkdir ~/actions-runner
cd ~/actions-runner
curl -fL -o actions-runner-osx-arm64-2.336.0.tar.gz \
  https://github.com/actions/runner/releases/download/v2.336.0/actions-runner-osx-arm64-2.336.0.tar.gz
printf '%s\n' '8e8839c49b7060b6b2154f4931f815df330c27f167d53ef2239ee3dfce28b079  actions-runner-osx-arm64-2.336.0.tar.gz' | shasum -a 256 -c -
tar xzf actions-runner-osx-arm64-2.336.0.tar.gz
```

Obtain the repository-scoped short-lived token from Phoenix. Keep it out of chat, commits and
shell history; read it at a hidden prompt before configuring:

```bash
read -rs -p 'Phoenix registration token: ' runner_token; printf '\n'
./config.sh --url https://github.com/AI20K-Build-Phase-Cohort-5/P-163 \
  --token "$runner_token" --name team-163-shoxieje --labels team-163 --unattended
unset runner_token
```

If GitHub rejects the supplied token as expired or invalid, stop and obtain a new one from
the user. Do not guess or substitute a token or a different runner version.

For each CI session, keep this foreground terminal open:

```bash
cd ~/actions-runner
./run.sh
```

Verify **online / idle** in Phoenix before triggering CI. After jobs finish, press Ctrl-C;
verify the runner goes offline. Do not stop it while a job is executing. No `svc.sh` service
is installed. The runner keeps its configuration and caches for the next manual start.

Prerequisites: Git, Docker/Compose (OrbStack on this laptop), and `libomp` for macOS XGBoost.
Actions install uv and Bun; uv reads Python from `.python-version`. GitHub automatically updated the listener from the installed 2.336.0 to 2.338.2 when it
connected on 04/12/2026; no alternate installer was substituted.

## CI and CD behavior

- CI uses `runs-on: self-hosted`, supplementing the shared Phoenix pool. One runner process
  accepts one job at a time. Required `check` always validates attribution. Documentation-only
  changes skip dependency installs and tests. Frontend-only changes do not start PostgreSQL.
  Backend contracts check both languages and the API. Workflow/lock changes exercise all gates.
- uv and Bun retain their caches locally on each self-hosted runner; CI neither uploads large
  caches nor prunes the user's shared dependency cache. Bun and the image builder use frozen
  lockfiles and Bun 1.3.13.
- Database tests follow the fast gate. TestClient runs the real app in-process, so only
  PostgreSQL starts: no app image build, Mailpit, proxy, workers or model downloads. Each job
  gets a unique Compose project and loopback port and cleans up only its own volumes.
- Training implementation tests run for training/shared-toolchain changes, in a separate
  process from XGBoost. They use synthetic fixtures and do not fit a release model.
- New commits cancel obsolete CI runs. A merge whose tree already passed on its pull request
  runs no job again on `main`. Deployment (D-061) follows a passed `check` on `main`,
  one at a time, on this runner only (`team-163`): it is the machine with the EC2 SSH key
  (`~/.ssh/ekyc-ec2.conf`). `deploy/ship.sh` fast-forwards the EC2 checkout from a git bundle,
  rebuilds, restarts and runs the private checks, and returns to the previous commit when they
  fail. A deploy waits in the queue while the runner is off.

Use `actionlint`, `shellcheck scripts/test.sh deploy/*.sh`, and the CI routing unit tests for
local verification. After registration, also record a real PR run and its runner/conclusion;
local checks alone do not prove that GitHub dispatch works.
