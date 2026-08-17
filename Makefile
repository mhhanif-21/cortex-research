.PHONY: up build down clean

up:
	npx supabase start
	docker compose up

build:
	npx supabase start
	docker compose build --no-cache

down:
	docker compose down
	npx supabase stop

clean:
	docker compose down -v
	npx supabase stop

.PHONY: test-contracts
test-contracts:
	docker run --rm -v $$(pwd):/app -w /app python:3.12-slim bash -c "pip install -r tests/requirements.txt && PYTHONPATH=/app python3 -m pytest tests/contracts/"

.PHONY: test-db
test-db:
	bash scripts/test_db.sh

.PHONY: s5a-readiness
s5a-readiness:
	docker version --format "{{.Server.Version}}"
	docker compose run --rm --build -e S5A_EXECUTION_BOUNDARY=docker -v "$$(pwd)/scripts:/app/scripts:ro" compute-worker python /app/scripts/s5a_terminal_e2e.py readiness

.PHONY: s5a-e2e
s5a-e2e:
	docker compose run --rm --build -e S5A_EXECUTION_BOUNDARY=docker -e S5A_LIVE_ARXIV_APPROVED=yes -e S5A_LIVE_TRANSLATOR_APPROVED=yes -e S5A_LIVE_GEMINI_APPROVED=yes -v "$$(pwd)/scripts:/app/scripts:ro" compute-worker python /app/scripts/s5a_e2e.py

.PHONY: client-test
client-test:
	docker build --pull -f client/Dockerfile -t cortex-research-client-test client
	docker run --rm cortex-research-client-test

