FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Install system dependencies if any
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements*.txt ./

RUN pip install --no-cache-dir -r requirements.txt
RUN pip install --no-cache-dir -r requirements-test.txt

# Copy source code and tests
COPY src ./src
COPY tests ./tests
COPY contracts ./contracts
COPY alembic ./alembic
COPY alembic.ini ./

# Expose port
EXPOSE 8000

# Start command
CMD ["uvicorn", "core_service.app:create_app", "--host", "0.0.0.0", "--port", "8000", "--factory"]
