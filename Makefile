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

.PHONY: seed
seed:
	PYTHONPATH=core-service/src python3 -m core_service.seed

.PHONY: test-contracts
test-contracts:
	docker run --rm -v $$(pwd):/app -w /app python:3.12-slim bash -c "pip install -r tests/requirements.txt && PYTHONPATH=/app python3 -m pytest tests/contracts/"

.PHONY: test-db
test-db:
	bash scripts/ci/test_db.sh

.PHONY: test-core
test-core:
	bash scripts/ci/test_db.sh $(if $(TEST_TARGET),$(TEST_TARGET),../core-service/tests/)

.PHONY: test-worker
test-worker:
	bash scripts/ci/test_compute_worker_db.sh $(if $(TEST_TARGET),$(TEST_TARGET),../compute-worker/tests/)

.PHONY: test-worker-eval
test-worker-eval:
	bash scripts/ci/test_compute_worker_db.sh ../tests/compute_worker/

.PHONY: test-e2e
test-e2e:
	bash scripts/ci/test_compute_worker_db.sh $(if $(TEST_TARGET),$(TEST_TARGET),../tests/e2e/)

.PHONY: test-tools
test-tools:
	docker run --rm -v $$(pwd):/app -w /app python:3.12-slim bash -c "pip install pytest pytest-asyncio && PYTHONPATH=/app/scripts/tools python3 -m pytest tests/tools/"

.PHONY: test-infra check-line-limits azure-audit database-audit azure-validate
CORE_RUNTIME_VERIFY_IMAGE ?= cortex-core-service:phase1-check
WORKER_RUNTIME_VERIFY_IMAGE ?= cortex-compute-worker:phase1-check
.PHONY: verify-shared-runtime
verify-shared-runtime:
	docker build --target runtime -f core-service/Dockerfile -t $(CORE_RUNTIME_VERIFY_IMAGE) .
	docker run --rm $(CORE_RUNTIME_VERIFY_IMAGE) python -c 'from core_service.domain.job_queue_enqueue import enqueue_job; from persistence.job_queue_enqueue import enqueue_job as shared; assert callable(enqueue_job) and callable(shared); print("Core shared persistence import OK")'
	docker build --target runtime -f compute-worker/Dockerfile -t $(WORKER_RUNTIME_VERIFY_IMAGE) .
	docker run --rm $(WORKER_RUNTIME_VERIFY_IMAGE) python -c 'from compute_worker.repository.job_enqueue import enqueue_job; from persistence.job_queue_enqueue import enqueue_job as shared; assert callable(enqueue_job) and callable(shared); print("Worker shared persistence import OK")'

test-infra:
	docker run --rm -v "$$(pwd):/app" -w /app -e PYTHONPATH=/app/core-service/src:/app/compute-worker/src:/app/scripts/tools:/app python:3.12-slim bash -c 'pip install -r core-service/requirements-test.txt -r compute-worker/tests/requirements.txt && python -m pytest infra/azure/tests/'

check-line-limits:
	docker run --rm -v "$$(pwd):/app:ro" -w /app python:3.12-slim python scripts/ci/check_line_limits.py --root .

ENV ?= production
DATABASE_SOURCE ?= azure
MODE ?= what-if
azure-audit:
	python3 scripts/tools/deployment_audit.py --environment "$(ENV)"

database-audit:
	python3 scripts/tools/database_audit.py --environment "$(ENV)" --source "$(DATABASE_SOURCE)"

.PHONY: migration-verify
migration-verify:
	PYTHONPATH=. python3 scripts/tools/migration_verify.py --environment "$(ENV)" --source "$(DATABASE_SOURCE)" $(if $(BASELINE),--baseline "$(BASELINE)",)

.PHONY: validation-database validation-database-verify
VALIDATION_DATABASE_ENV ?= .env.validation
PRODUCTION_DATABASE_ENV ?= .env
VALIDATION_DATABASE_IMAGE ?= cortex-core-service:validation-database
validation-database:
	python3 scripts/tools/validation_database.py compare --production-env "$(PRODUCTION_DATABASE_ENV)" --validation-env "$(VALIDATION_DATABASE_ENV)"
	docker build --rm --target runtime -f core-service/Dockerfile -t "$(VALIDATION_DATABASE_IMAGE)" .
	docker run --rm --env-file "$(VALIDATION_DATABASE_ENV)" -v "$$(pwd):/workspace:ro" -w /app "$(VALIDATION_DATABASE_IMAGE)" python /workspace/scripts/tools/validation_database.py migrate

validation-database-verify:
	python3 scripts/tools/validation_database.py compare --production-env "$(PRODUCTION_DATABASE_ENV)" --validation-env "$(VALIDATION_DATABASE_ENV)"
	docker run --rm --env-file "$(VALIDATION_DATABASE_ENV)" -v "$$(pwd):/workspace:ro" -w /app "$(VALIDATION_DATABASE_IMAGE)" python /workspace/scripts/tools/validation_database.py verify

azure-validate:
	python3 scripts/tools/azure_validation.py --environment "$(ENV)" --mode "$(MODE)"

PHASE ?= foundation
APPLY ?= 0
.PHONY: validation-provision
validation-provision:
	python3 scripts/tools/validation_provision.py --environment "$(ENV)" --phase "$(PHASE)" $(if $(filter 1 true yes,$(APPLY)),--apply,)


.PHONY: exc-format-test
exc-format-test:
	docker run --rm -v $$(pwd):/workspace -w /workspace/docs/research -e PYTHONPATH=/workspace/compute-worker/src:/workspace -e PYTHONDONTWRITEBYTECODE=1 python:3.12-slim bash -c "pip install -q -r /workspace/compute-worker/tests/requirements.txt && python -m pytest -q -p no:cacheprovider $(if $(TEST),$(TEST),.)"

EXC_FORMAT_DOCKER = docker compose run --rm --build -e S5A_EXECUTION_BOUNDARY=docker -e S5A_LIVE_ARXIV_APPROVED=yes -e S5A_LIVE_GEMINI_APPROVED=yes -v "$$(pwd)/docs/research:/app/research" compute-worker python /app/research/run_research_format_pipeline.py --live-llm
EXC_FORMAT_ARGS = $(if $(ARXIV),--arxiv-id "$(ARXIV)",) $(if $(RUN),--run-dir "$(RUN)",) $(if $(CATEGORY),--category "$(CATEGORY)",) $(if $(QUERY),--query "$(QUERY)",) $(ARGS)

.PHONY: exc-format-1
exc-format-1:
	$(EXC_FORMAT_DOCKER) $(if $(FORMAT),--format "$(FORMAT)",) $(EXC_FORMAT_ARGS)

.PHONY: exc-format-3
exc-format-3:
	$(EXC_FORMAT_DOCKER) --format "$(if $(FORMAT),$(FORMAT),03-matrix)" $(EXC_FORMAT_ARGS)

.PHONY: exc-format-7
exc-format-7:
	$(EXC_FORMAT_DOCKER) --format "$(if $(FORMAT),$(FORMAT),07-number-facts)" $(EXC_FORMAT_ARGS)

.PHONY: exc-format-9
exc-format-9:
	$(EXC_FORMAT_DOCKER) --format "$(if $(FORMAT),$(FORMAT),09-critical-review)" $(EXC_FORMAT_ARGS)

.PHONY: diagnose
diagnose:
	python3 scripts/tools/diagnose_incident.py $(if $(ID),--id "$(ID)",) $(if $(SINCE),--since "$(SINCE)",) $(if $(SEARCH),--search "$(SEARCH)",) $(if $(SOURCE),--source "$(SOURCE)",) $(if $(ALL_LINES),--all-lines,) $(if $(DRY_RUN),--dry-run,)

.PHONY: lint
lint:
	docker run --rm -v $$(pwd):/app -w /app python:3.12-slim sh -c "python scripts/ci/check_cleanliness.py && python -m compileall -q contracts persistence core-service/src compute-worker/src scripts"

.PHONY: test
test: test-contracts test-db test-core test-worker test-worker-eval test-e2e test-tools client-test

.PHONY: terminal-readiness
terminal-readiness:
	docker version --format "{{.Server.Version}}"
	docker compose run --rm --build -e TERMINAL_EXECUTION_BOUNDARY=docker -v "$$(pwd)/scripts/tools:/app/scripts/tools:ro" compute-worker python /app/scripts/tools/terminal_readiness.py readiness

.PHONY: terminal-e2e
terminal-e2e:
	docker compose run --rm --build -e TERMINAL_EXECUTION_BOUNDARY=docker -e TERMINAL_LIVE_ARXIV_APPROVED=yes -e TERMINAL_LIVE_TRANSLATOR_APPROVED=yes -e TERMINAL_LIVE_GEMINI_APPROVED=yes -v "$$(pwd)/scripts/tools:/app/scripts/tools:ro" compute-worker python /app/scripts/tools/terminal_pipeline_e2e.py

CLIENT_TEST_IMAGE ?= cortex-research-client-test

.PHONY: client-test
client-test:
	docker build -f client/Dockerfile -t $(CLIENT_TEST_IMAGE) client
	docker run --rm $(CLIENT_TEST_IMAGE) flutter test --reporter expanded $(TEST_FILES)

.PHONY: client-format
client-format:
	docker build -f client/Dockerfile -t $(CLIENT_TEST_IMAGE) client
	docker run --rm -v "$$(pwd)/client/lib:/app/lib" -v "$$(pwd)/client/test:/app/test" -v "$$(pwd)/client/tool:/app/tool" -w /app $(CLIENT_TEST_IMAGE) dart format $(if $(FORMAT_FILES),$(FORMAT_FILES),lib test tool)

.PHONY: client-lint
client-lint:
	docker build -f client/Dockerfile -t $(CLIENT_TEST_IMAGE) client
	docker run --rm $(CLIENT_TEST_IMAGE) sh -c "flutter analyze --fatal-infos --fatal-warnings && dart format --output=none --set-exit-if-changed lib test tool"

.PHONY: client-web-transport-check
client-web-transport-check:
	docker build -f client/Dockerfile -t $(CLIENT_TEST_IMAGE) client
	docker run --rm $(CLIENT_TEST_IMAGE) dart compile js tool/platform_transport_web_check.dart -o /tmp/platform_transport_web_check.js

.PHONY: client-apk-debug
client-apk-debug:
	mkdir -p apk-output
	@VAULT="cortexresearchkvithrpghh"; \
	CORE_URL="https://cortex-core.bravepebble-fe184b05.indonesiacentral.azurecontainerapps.io"; \
	SB_URL=$$(az keyvault secret show --vault-name $$VAULT --name supabase-url --query value -o tsv 2>/dev/null); \
	SB_KEY=$$(az keyvault secret show --vault-name $$VAULT --name supabase-anon-key --query value -o tsv 2>/dev/null); \
	docker build -f client/Dockerfile.android -t cortex-research-client-android client && \
	docker run --rm -v "$$(pwd)/apk-output:/out" -v cortex-research-android-user:/root/.android -v cortex-research-android-gradle:/root/.gradle cortex-research-client-android sh -c "flutter build apk --debug --dart-define=CORE_API_BASE_URL=$$CORE_URL --dart-define=SUPABASE_URL=$$SB_URL --dart-define=SUPABASE_ANON_KEY=$$SB_KEY --dart-define=ANDROID_APPLICATION_ID=com.cortexresearch.client --dart-define=CLIENT_RUNTIME_MODE=production --dart-define=CLIENT_REPOSITORY_BINDING=core-http && cp build/app/outputs/flutter-apk/app-debug.apk /out/cortex-research-client-debug.apk && stat -c 'APK path=%n timestamp=%y size_bytes=%s' /out/cortex-research-client-debug.apk"

.PHONY: deploy
deploy:
	scripts/deploy.sh release --environment "$(ENV)" --release "$(RELEASE)"

.PHONY: deploy-core
deploy-core:
	scripts/deploy.sh core --environment "$(ENV)" --release "$(RELEASE)"

.PHONY: deploy-worker
deploy-worker:
	scripts/deploy.sh worker --environment "$(ENV)" --release "$(RELEASE)"

.PHONY: migrate
migrate:
	scripts/deploy.sh migrate --environment "$(ENV)" --release "$(RELEASE)"

.PHONY: deploy-status
deploy-status:
	scripts/deploy.sh status --environment "$(ENV)"

.PHONY: rollback
rollback:
	scripts/deploy.sh rollback --environment "$(ENV)" --release "$(RELEASE)"

RELEASE ?=
.PHONY: release-check readiness-check client-apk-release client-apk-verify client-apk-preflight
release-check:
	scripts/deploy.sh release-check --environment "$(ENV)" --release "$(RELEASE)"

readiness-check:
	scripts/deploy.sh readiness-check --environment "$(ENV)"

client-apk-preflight:
	python3 scripts/tools/android_release.py preflight --environment "$(ENV)"

client-apk-release:
	python3 scripts/tools/android_release.py build --environment "$(ENV)"

client-apk-verify:
	python3 scripts/tools/android_release.py verify --environment "$(ENV)"

.PHONY: docker-clean
docker-clean:
	@echo "Pruning temporary Docker layers and dangling artifacts..."
	docker image prune -f
	docker builder prune -f

.PHONY: docker-status
docker-status:
	@echo "=== Docker Disk Usage Summary ==="
	docker system df

