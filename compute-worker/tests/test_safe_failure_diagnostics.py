"""Memverifikasi lokasi error tersedia tanpa mengekspos pesan rahasia exception."""
import json
import logging
from compute_worker.service.structured_logging import safe_exception_fields, StructuredJsonFormatter


def test_safe_exception_records_location_without_message_or_locals():
    """Exception nyata menghasilkan tipe/lokasi, sedangkan pesan dan nilai lokal tidak masuk log."""
    confidential = "private-sensitive-value"
    try:
        raise ValueError(confidential)
    except ValueError as error:
        fields = safe_exception_fields(error)
    record = logging.makeLogRecord({"name": "worker.test", "msg": "Execution failed", **fields})
    result = StructuredJsonFormatter().format(record)
    assert confidential not in result
    payload = json.loads(result)
    assert payload["error_type"] == "ValueError"
    assert "test_safe_failure_diagnostics.py" in payload["error_location"]
