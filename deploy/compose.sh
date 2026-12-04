#!/usr/bin/env bash
# Explicit files exclude compose.override.yml (development ports and reload).
set -euo pipefail
cd "$(dirname "$0")/.."
exec docker compose --env-file "${DEPLOY_ENV:-deploy/.env}" \
  -f compose.yml -f compose.deploy.yml --profile triton "$@"
