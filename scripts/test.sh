#!/usr/bin/env bash
# API tests use TestClient in-process: start only a disposable PostgreSQL, not an app image.
set -euo pipefail
cd "$(dirname "$0")/.."
export COMPOSE_PROJECT_NAME="ekyc-ci-${GITHUB_RUN_ID:-local-$$}-${GITHUB_RUN_ATTEMPT:-1}"
export CI_POSTGRES_PASSWORD
CI_POSTGRES_PASSWORD=$(openssl rand -hex 24)
compose=(docker compose -f compose.ci.yml)
ci_images=""
cleanup() {
  local status=$?
  trap - EXIT
  "${compose[@]}" down -v --remove-orphans || true
  if [[ -n "$ci_images" ]]; then rm -rf -- "$ci_images"; fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
"${compose[@]}" up -d --wait --wait-timeout 60 db
ci_address=$("${compose[@]}" port db 5432)
export DATABASE_URL="postgresql://postgres:${CI_POSTGRES_PASSWORD}@${ci_address}/ekyc"
export LLM_PROVIDER=disabled FASTAPI_ENV=development
ci_images=$(mktemp -d "${TMPDIR:-/tmp}/ekyc-ci-images.XXXXXX")
export IMAGE_STORE_DIR="$ci_images"
uv run --directory backend bash scripts/prestart.sh
uv run --directory backend pytest tests/integration -q "$@"
