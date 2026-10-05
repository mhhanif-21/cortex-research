"""Pengujian unit helper diagnostik insiden tanpa memanggil Azure."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY_ROOT / "scripts" / "tools"))

import diagnose_incident as diag  # noqa: E402


@pytest.mark.parametrize(
    ("value", "expected_seconds"),
    [("45s", 45), ("30m", 1800), ("24h", 86400), ("7d", 604800)],
)
def test_parse_window_valid(value: str, expected_seconds: int) -> None:
    assert diag.parse_window(value) == timedelta(seconds=expected_seconds)


@pytest.mark.parametrize("value", ["", "abc", "0h", "10x", "-5m", "h"])
def test_parse_window_invalid(value: str) -> None:
    with pytest.raises(ValueError):
        diag.parse_window(value)


def test_window_start_uses_reference_time() -> None:
    reference = datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc)
    assert diag.window_start(timedelta(hours=2), reference) == datetime(
        2026, 10, 4, 10, 0, tzinfo=timezone.utc
    )


def test_redact_text_masks_database_password() -> None:
    line = "connect postgresql://postgres:sup3rsecret@db:5432/cortex now"
    redacted = diag.redact_text(line)
    assert "sup3rsecret" not in redacted
    assert "postgresql://postgres:***@db" in redacted


@pytest.mark.parametrize(
    "line",
    [
        "Authorization: Bearer abcdef123456",
        "api_key=sk-live-1234567890",
        "SUPABASE_ANON_KEY=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.abcdefghij.klmnopqrst",
        "password=hunter2",
    ],
)
def test_redact_text_removes_secret_material(line: str) -> None:
    redacted = diag.redact_text(line)
    assert "abcdef123456" not in redacted
    assert "sk-live-1234567890" not in redacted
    assert "hunter2" not in redacted
    assert "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" not in redacted


def test_redact_text_masks_query_parameter_key() -> None:
    line = (
        "INFO:httpx:HTTP Request: POST https://generativelanguage.googleapis.com/"
        'v1beta/models/gemini-3.5-flash-lite:generateContent?key=AQ.Ab8FakeTokenValue123 "HTTP/1.1 200 OK"'
    )
    redacted = diag.redact_text(line)
    assert "AQ.Ab8FakeTokenValue123" not in redacted
    assert "?key=***" in redacted


def test_redact_text_masks_goog_api_key_header() -> None:
    line = "headers: {'x-goog-api-key': 'AQ.Ab8FakeTokenValue123'}"
    redacted = diag.redact_text(line)
    assert "AQ.Ab8FakeTokenValue123" not in redacted


def test_normalize_signature_groups_variable_values() -> None:
    first = "2026-10-04T07:20:39Z ERROR report 8f3c1d2e-1111-2222-3333-444455556666 failed after 12 attempts"
    second = "2026-10-05T09:01:02Z ERROR report 9999aaaa-bbbb-cccc-dddd-eeeeffff0000 failed after 47 attempts"
    assert diag.normalize_signature(first) == diag.normalize_signature(second)


def test_signature_counts_orders_by_frequency() -> None:
    lines = ["ERROR alpha", "ERROR alpha", "WARNING beta"]
    ranked = diag.signature_counts(lines)
    assert ranked[0][1] == 2
    assert ranked[1][1] == 1


def test_build_log_query_includes_source_and_filters() -> None:
    options = diag.DiagnosticOptions(
        since=timedelta(hours=6),
        source="all",
        contains="corr-123",
        severity_only=True,
        limit=50,
    )
    query = diag.build_log_query(options, "2026-10-04T00:00:00Z")
    assert "ContainerAppConsoleLogs_CL" in query
    assert 'ContainerAppName_s == "cortex-core"' in query
    assert 'ContainerJobName_s == "cortex-worker"' in query
    assert 'Log_s has "corr-123"' in query
    assert "matches regex" in query
    assert "top 50 by TimeGenerated desc" in query


@pytest.mark.parametrize(
    ("source", "needle"),
    [("core", 'ContainerAppName_s == "cortex-core"'), ("worker", 'ContainerJobName_s == "cortex-worker"')],
)
def test_build_log_query_restricts_source(source: str, needle: str) -> None:
    options = diag.DiagnosticOptions(
        since=timedelta(hours=1), source=source, contains=None, severity_only=False, limit=10
    )
    query = diag.build_log_query(options, "2026-10-04T00:00:00Z")
    assert needle in query
    assert "or ContainerJobName_s" not in query


def test_main_dry_run_prints_query(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = diag.main(["--dry-run", "--since", "6h", "--id", "abc"])
    captured = capsys.readouterr().out
    assert exit_code == 0
    assert "ContainerAppConsoleLogs_CL" in captured
    assert 'Log_s has "abc"' in captured


def _sample_result(
    rows: list[dict] | None = None, notes: list[str] | None = None
) -> diag.DiagnosticResult:
    context = diag.azure.RuntimeContext(
        core_image="core:1",
        worker_image="worker:1",
        migrate_image="migrate:1",
        job_executions=[
            {
                "name": "cortex-worker-x",
                "status": "Failed",
                "start": "2026-10-04T00:00:00Z",
                "end": "2026-10-04T00:05:00Z",
            }
        ],
    )
    return diag.DiagnosticResult(
        workspace="ws",
        resource_group="rg",
        context=context,
        log_rows=rows
        if rows is not None
        else [
            {
                "TimeGenerated": "2026-10-04T00:01:00Z",
                "Log_s": "ERROR postgresql://postgres:sup3rsecret@db failed",
                "ContainerJobName_s": "cortex-worker",
            }
        ],
        notes=notes or [],
    )


def _sample_options() -> diag.DiagnosticOptions:
    return diag.DiagnosticOptions(
        since=timedelta(hours=1), source="all", contains=None, severity_only=True, limit=10
    )


def test_render_bundle_includes_sections_and_redacts() -> None:
    bundle = diag.render_bundle(_sample_result(), _sample_options())
    for section in ("## runtime", "## job_executions", "## signatures", "## log_rows"):
        assert section in bundle
    assert "sup3rsecret" not in bundle
    assert "core:1" in bundle


def test_render_bundle_includes_notes() -> None:
    result = _sample_result(rows=[], notes=["query severity gagal: timeout"])
    bundle = diag.render_bundle(result, _sample_options())
    assert "## notes" in bundle
    assert "query severity gagal" in bundle


def test_write_bundle_creates_file(tmp_path: Path) -> None:
    path = diag.write_bundle(
        _sample_result(),
        _sample_options(),
        output_dir=str(tmp_path),
        now=datetime(2026, 10, 4, 12, 0, tzinfo=timezone.utc),
    )
    assert path.name == "diagnose-20261004T120000Z.log"
    assert path.read_text(encoding="utf-8").startswith("workspace: ws")


def test_main_returns_zero_when_rows_present(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(diag, "collect", lambda options, since_iso: _sample_result())
    monkeypatch.setattr(diag, "write_bundle", lambda result, options, **kwargs: tmp_path / "b.log")
    assert diag.main([]) == 0
    assert "bundle=" in capsys.readouterr().out


def test_main_returns_two_when_no_rows(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(diag, "collect", lambda options, since_iso: _sample_result(rows=[]))
    monkeypatch.setattr(diag, "write_bundle", lambda result, options, **kwargs: tmp_path / "b.log")
    assert diag.main([]) == 2


def test_main_returns_one_on_azure_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(options: diag.DiagnosticOptions, since_iso: str) -> diag.DiagnosticResult:
        raise diag.azure.AzureCommandError("az gagal")

    monkeypatch.setattr(diag, "collect", boom)
    assert diag.main([]) == 1
