# Image dependency bersama untuk suite Python tanpa source atau konfigurasi aplikasi.
FROM postgres:15-bookworm AS postgres-client

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /workspace
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 liblz4-1 libzstd1 \
    && rm -rf /var/lib/apt/lists/*
COPY --from=postgres-client /usr/lib/postgresql/15/bin/pg_dump /usr/local/bin/pg_dump
COPY --from=postgres-client /usr/lib/postgresql/15/bin/pg_restore /usr/local/bin/pg_restore
COPY requirements.lock ./requirements.lock
COPY contracts/requirements.txt ./contracts/requirements.txt
COPY core-service/requirements.txt core-service/requirements-test.txt ./core-service/
COPY compute-worker/requirements.txt ./compute-worker/requirements.txt
COPY compute-worker/tests/requirements.txt ./compute-worker/tests/requirements.txt
COPY tests/requirements.txt ./tests/requirements.txt
RUN pip install --no-cache-dir -c requirements.lock \
    -r core-service/requirements-test.txt \
    -r compute-worker/tests/requirements.txt \
    -r tests/requirements.txt \
    && pip check

CMD ["python", "-m", "pytest"]
