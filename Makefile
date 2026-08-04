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

.PHONY: test-migrations
test-migrations:
	bash scripts/test_migrations.sh
