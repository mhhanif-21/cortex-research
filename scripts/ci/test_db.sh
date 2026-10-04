#!/bin/bash
set -e

echo "Setting up test network and database..."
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

TEST_TARGET=${1:-../tests/core-service/}

echo "Running tests against: $TEST_TARGET"
docker run --rm -v $(pwd):/workspace -w /workspace/core-service --network test-db-net \
  -e DATABASE_URL=postgresql://postgres:postgres@cortex-test-db:5432/cortex \
  -e PYTHONPATH=/workspace/core-service/src:/workspace/core-service:/workspace \
  python:3.12-slim bash -c "pip install -r requirements.txt alembic asyncpg psycopg2-binary pytest pytest-asyncio && python -m pytest $TEST_TARGET"
