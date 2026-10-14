FROM python:3.12-slim AS base

ARG VCS_REF=unknown

LABEL org.opencontainers.image.revision="${VCS_REF}"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src

WORKDIR /app

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin core

COPY core-service/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=core:core core-service/src ./src
COPY --chown=core:core contracts ./contracts
COPY --chown=core:core persistence ./src/persistence
COPY --chown=core:core core-service/alembic ./alembic
COPY --chown=core:core core-service/alembic.ini ./

FROM base AS test

COPY core-service/requirements-test.txt ./
RUN pip install --no-cache-dir -r requirements-test.txt
COPY --chown=core:core core-service/tests ./tests
RUN mkdir -p /app/.pytest_cache && chown core:core /app/.pytest_cache
USER core

FROM base AS runtime

USER core

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["uvicorn", "core_service.app:create_app", "--host", "0.0.0.0", "--port", "8000", "--factory"]
