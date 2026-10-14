"""Unit test konfigurasi logging worker agar URL httpx tidak bocor ke log."""

import json
import logging

from compute_worker.job_runner import configure_logging
from compute_worker.service.structured_logging import (
    StructuredJsonFormatter,
    StructuredJsonHandler,
)


def test_configure_logging_silences_httpx_url_logs(monkeypatch, caplog):
    """Log level httpx/httpcore dinaikkan dan handler capture tetap terpasang."""
    monkeypatch.setenv("LOG_LEVEL", "INFO")

    configure_logging()

    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
    assert caplog.handler in logging.getLogger().handlers


def test_structured_formatter_keeps_correlation_and_drops_unknown_fields():
    """Record JSON mempertahankan korelasi dan hanya memuat field allowlist."""
    record = logging.LogRecord(
        "compute_worker.lease_manager",
        logging.INFO,
        __file__,
        1,
        "Job execution outcome recorded",
        (),
        None,
    )
    record.job_id = "job-001"
    record.job_type = "report_generation"
    record.correlation_id = "correlation-001"
    record.outcome = "retryable"
    record.failure_code = "provider_timeout"
    record.attempt_count = 2
    record.processed_count = 1
    record.error_category = "provider"
    record.tenant_id = "unknown-tenant"
    record.payload = {"private": "content"}

    encoded = StructuredJsonFormatter().format(record)
    payload = json.loads(encoded)

    assert payload["correlation_id"] == "correlation-001"
    assert payload["job_id"] == "job-001"
    assert payload["attempt_count"] == 2
    assert "tenant_id" not in payload
    assert "payload" not in payload


def test_structured_formatter_redacts_secrets_and_full_uris():
    """Formatter menyamarkan rahasia pada pesan dan field yang diizinkan."""
    record = logging.LogRecord(
        "compute_worker.worker",
        logging.ERROR,
        __file__,
        1,
        "Request failed password=hunter2 token=abc123 Authorization: Bearer secret-token "
        "postgresql://db-user:db-password@database.internal:5432/private?token=uri-secret "
        "payload={'prompt': 'private prompt'}",
        (),
        None,
    )
    record.failure_code = "token=field-secret"
    record.job_type = "https://provider.internal/v1?key=uri-key"

    encoded = StructuredJsonFormatter().format(record)

    for secret in (
        "hunter2",
        "abc123",
        "secret-token",
        "db-user",
        "db-password",
        "uri-secret",
        "private prompt",
        "field-secret",
        "uri-key",
    ):
        assert secret not in encoded
    assert "[REDACTED_URL]" in encoded
    assert "[REDACTED]" in encoded


def test_configure_logging_is_idempotent(monkeypatch):
    """Pemanggilan berulang tidak menambahkan handler JSON duplikat."""
    monkeypatch.setenv("LOG_LEVEL", "INFO")

    configure_logging()
    root_logger = logging.getLogger()
    first_count = sum(
        isinstance(handler, StructuredJsonHandler) for handler in root_logger.handlers
    )
    configure_logging()
    second_count = sum(
        isinstance(handler, StructuredJsonHandler) for handler in root_logger.handlers
    )

    assert first_count == 1
    assert second_count == first_count
