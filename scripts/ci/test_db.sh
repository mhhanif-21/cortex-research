#!/bin/bash
set -e

RUN_SUFFIX=${RUN_SUFFIX:-$$}
NETWORK="test-db-net-${RUN_SUFFIX}"
DB_CONTAINER="cortex-test-db-${RUN_SUFFIX}"

echo "Setting up test network and database..."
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

TEST_TARGET=${1:-../tests/core-service/}

echo "Running tests against: $TEST_TARGET"
docker run --rm -v $(pwd):/workspace -w /workspace/core-service --network "$NETWORK" \
  -e DATABASE_URL=postgresql://postgres:postgres@$DB_CONTAINER:5432/cortex \
  -e PYTHONPATH=/workspace/core-service/src:/workspace/core-service:/workspace \
  python:3.12-slim bash -c "pip install -r requirements.txt alembic asyncpg psycopg2-binary pytest pytest-asyncio && python -m pytest $TEST_TARGET"
