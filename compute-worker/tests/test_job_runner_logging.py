"""Unit test konfigurasi logging worker agar URL httpx tidak bocor ke log."""

import logging

from compute_worker.job_runner import configure_logging


def test_configure_logging_silences_httpx_url_logs(monkeypatch):
    """Log level httpx/httpcore dinaikkan ke WARNING agar URL tidak tercatat."""
    monkeypatch.setenv("LOG_LEVEL", "INFO")

    configure_logging()

    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
