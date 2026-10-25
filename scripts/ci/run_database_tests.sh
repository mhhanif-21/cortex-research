#!/usr/bin/env bash
# Menjalankan suite Python pada database sementara dengan dependency image bersama.
set -euo pipefail

suite=${1:?Suite core atau worker wajib ditentukan.}
shift
case "$suite" in
    core)
        work_directory=core-service
        default_target=../tests/core-service/
        python_paths=/workspace/core-service/src:/workspace/core-service:/workspace
        ;;
    worker)
        work_directory=compute-worker
        default_target=../compute-worker/tests/
        python_paths=/workspace/compute-worker/src:/workspace/compute-worker:/workspace/scripts/tools:/workspace/core-service/src:/workspace
        ;;
    *)
        echo "Suite database tidak dikenal." >&2
        exit 2
        ;;
esac

RUN_SUFFIX=${RUN_SUFFIX:-$$}
if [[ ! "$RUN_SUFFIX" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]]; then
    echo "RUN_SUFFIX tidak valid." >&2
    exit 2
fi
NETWORK="test-db-net-${RUN_SUFFIX}"
DB_CONTAINER="cortex-test-db-${RUN_SUFFIX}"
PYTHON_TEST_IMAGE=${PYTHON_TEST_IMAGE:-cortex-python-tests}
NETWORK_CREATED=0
DATABASE_STARTED=0
project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

cleanup() {
    # Membersihkan hanya resource milik invocation ini dan mempertahankan exit code awal.
    local status=$?
    trap - EXIT
    if [[ "$DATABASE_STARTED" -eq 1 ]]; then
        docker stop "$DB_CONTAINER" || true
    fi
    if [[ "$NETWORK_CREATED" -eq 1 ]]; then
        docker network rm "$NETWORK" || true
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

wait_for_database() {
    # Menunggu readiness PostgreSQL sebelum pytest dan fixture migrasi dijalankan.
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
    test_targets=("$default_target")
fi

echo "Setting up isolated ${suite} database..."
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
docker run --rm -v "$project_root:/workspace" -w "/workspace/$work_directory" --network "$NETWORK" \
    -e DATABASE_URL="postgresql://postgres:postgres@${DB_CONTAINER}:5432/cortex" \
    -e PYTHONPATH="$python_paths" \
    "$PYTHON_TEST_IMAGE" python -m pytest "${test_targets[@]}"
