#!/bin/bash
set -e

echo "Setting up test network and database for compute-worker..."
docker network create test-db-net || true
docker run --rm -d --name cortex-test-db --network test-db-net \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=cortex \
  pgvector/pgvector:pg15

cleanup() {
    echo "Cleaning up..."
    docker stop cortex-test-db || true
    docker network rm test-db-net || true
}
trap cleanup EXIT

# wait for db to start
sleep 3

TEST_TARGET=${1:-../compute-worker/tests/}

echo "Running tests against: $TEST_TARGET"
docker run --rm -v $(pwd):/workspace -w /workspace/compute-worker --network test-db-net \
  -e DATABASE_URL=postgresql://postgres:postgres@cortex-test-db:5432/cortex \
  -e PYTHONPATH=/workspace/compute-worker/src:/workspace/compute-worker:/workspace/scripts/tools:/workspace/core-service/src:/workspace \
  python:3.12-slim bash -c "pip install -r tests/requirements.txt && python -m pytest $TEST_TARGET"
