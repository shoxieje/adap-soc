#! /usr/bin/env sh

# Exit in case of error
set -e
set -x

# Own project name: `down -v` below must never remove the dev stack's volumes.
export COMPOSE_PROJECT_NAME=agentic-ekyc-test

docker compose build
docker compose down -v --remove-orphans # Remove possibly previous broken stacks left hanging after an error
docker compose run --rm backend bash scripts/prestart.sh
docker compose up -d
# The tests run the job worker in-process on their stubs; the stack's own workers would take
# those jobs first and run the real checks on them.
docker compose stop worker-checks worker-monitor
# The image leaves tests out (it is also the deploy image); copy them into the running container.
docker compose cp backend/tests backend:/app/backend/tests
docker compose exec -T backend bash scripts/tests-start.sh "$@"
docker compose down -v --remove-orphans
