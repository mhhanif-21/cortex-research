#!/usr/bin/env bash
set -euo pipefail

RUN_SUFFIX=${RUN_SUFFIX:-$$}
NETWORK="test-db-net-${RUN_SUFFIX}"
DB_CONTAINER="cortex-test-db-${RUN_SUFFIX}"
NETWORK_CREATED=0
DATABASE_STARTED=0

cleanup() {
    echo "Cleaning up..."
    if [[ "$DATABASE_STARTED" -eq 1 ]]; then
        docker stop "$DB_CONTAINER" || true
    fi
    if [[ "$NETWORK_CREATED" -eq 1 ]]; then
        docker network rm "$NETWORK" || true
    fi
}
trap cleanup EXIT

wait_for_database() {
    local attempt
    for ((attempt = 1; attempt <= 30; attempt++)); do
        if docker exec "$DB_CONTAINER" pg_isready -U postgres -d cortex >/dev/null 2>&1; then
            return 0
        fi
        sleep 1
    done
    echo "PostgreSQL test database did not become ready." >&2
    return 1
}

test_targets=("$@")
if [[ "${#test_targets[@]}" -eq 0 ]]; then
    test_targets=("../compute-worker/tests/")
fi

echo "Setting up test network and database for compute-worker..."
docker network create "$NETWORK"
NETWORK_CREATED=1
docker run --rm -d --name "$DB_CONTAINER" --network "$NETWORK" \
    -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=cortex \
    pgvector/pgvector:pg15
DATABASE_STARTED=1
wait_for_database

printf 'Running tests against:'
printf ' %q' "${test_targets[@]}"
printf '\n'
docker run --rm -v "$(pwd):/workspace" -w /workspace/compute-worker --network "$NETWORK" \
    -e DATABASE_URL="postgresql://postgres:postgres@${DB_CONTAINER}:5432/cortex" \
    -e PYTHONPATH=/workspace/compute-worker/src:/workspace/compute-worker:/workspace/scripts/tools:/workspace/core-service/src:/workspace \
    python:3.12-slim bash -c \
    'pip install -r tests/requirements.txt && python -m pytest "$@"' \
    pytest-runner "${test_targets[@]}"
