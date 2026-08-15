# Worker image for the Azure Container Apps Job boundary.
# The runtime stage contains only production dependencies and source code;
# the test stage is used for deterministic image-readiness checks.

FROM python:3.12.8-slim-bookworm AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install dependencies as root, then run the worker as an unprivileged user.
RUN groupadd --system --gid 10001 worker \
    && useradd --system --uid 10001 --gid 10001 --no-create-home worker

COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src

FROM base AS runtime

# Test fixtures are synthetic development inputs and are not part of the
# deployable Worker image boundary.
RUN rm -rf /app/src/compute_worker/adapters/fixtures \
    && chown -R worker:worker /app

USER worker

# One bounded invocation is the local equivalent of an ACA Job execution.
CMD ["python", "-m", "compute_worker.job_runner"]

FROM base AS test

COPY tests/requirements.txt ./tests/requirements.txt
RUN pip install --no-cache-dir -r tests/requirements.txt
COPY tests ./tests
COPY smoke ./smoke
RUN chown -R worker:worker /app

USER worker
CMD ["pytest", "-q", "smoke"]
