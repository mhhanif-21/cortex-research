#!/bin/bash
set -e

RUN_SUFFIX=${RUN_SUFFIX:-$$}
NETWORK="test-db-net-${RUN_SUFFIX}"
DB_CONTAINER="cortex-test-db-${RUN_SUFFIX}"

echo "Setting up test network and database for compute-worker..."
docker network create "$NETWORK" || true
docker run --rm -d --name "$DB_CONTAINER" --network "$NETWORK" \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=cortex \
  pgvector/pgvector:pg15

cleanup() {
    echo "Cleaning up..."
    docker stop "$DB_CONTAINER" || true
    docker network rm "$NETWORK" || true
}
trap cleanup EXIT

# wait for db to start
sleep 3

TEST_TARGET=${1:-../compute-worker/tests/}

echo "Running tests against: $TEST_TARGET"
docker run --rm -v $(pwd):/workspace -w /workspace/compute-worker --network "$NETWORK" \
  -e DATABASE_URL=postgresql://postgres:postgres@$DB_CONTAINER:5432/cortex \
  -e PYTHONPATH=/workspace/compute-worker/src:/workspace/compute-worker:/workspace/scripts/tools:/workspace/core-service/src:/workspace \
  python:3.12-slim bash -c "pip install -r tests/requirements.txt && python -m pytest $TEST_TARGET"
