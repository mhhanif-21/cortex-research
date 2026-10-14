"""Uji kontrak audit deployment tanpa memanggil Azure atau database nyata."""

from __future__ import annotations

import io
import json
import runpy
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

import database_audit
import deployment_audit
import deployment_audit_config

ROOT = Path(__file__).resolve().parents[2]


def _required_config() -> dict[str, str]:
    """Membangun konfigurasi resource nonrahasia minimum untuk skenario audit."""

    return {
        "resource_group": "cortex-validation-rg",
        "core_app": "cortex-core",
        "worker_job": "cortex-worker",
        "migrate_job": "cortex-migrate",
        "registry": "cortexregistry",
    }


def _write_config(root: Path, environment: str, config: object) -> None:
    """Menulis file parameter sementara dalam direktori uji terisolasi."""

    directory = root / "infra" / "azure"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{environment}.audit.local.json").write_text(json.dumps(config))


def test_redact_masks_connection_strings_jwt_bearer_and_keys() -> None:
    """Redaksi menyamarkan URI penuh, JWT, bearer, dan pasangan key rahasia."""

    message = (
        "postgresql://audit-user:database-secret@db.internal:5432/app "
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.signature-secret "
        "Bearer bearer-secret api_key=key-secret"
    )

    redacted = deployment_audit_config.redact(message)

    for secret in (
        "audit-user",
        "database-secret",
        "signature-secret",
        "bearer-secret",
        "key-secret",
    ):
        assert secret not in redacted
    assert "[DATABASE_URL_REDACTED]" in redacted
    assert "[JWT_REDACTED]" in redacted
    assert "Bearer [REDACTED]" in redacted


def test_load_config_uses_production_defaults_from_deploy_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Konfigurasi production mengambil nilai default resource dari deploy.sh."""

    deploy_script = tmp_path / "scripts" / "deploy.sh"
    deploy_script.parent.mkdir(parents=True)
    deploy_script.write_text(
        'RESOURCE_GROUP="${RESOURCE_GROUP:-rg-default}"\n'
        'CORE_APP="${CORE_APP:-core-default}"\n'
        'WORKER_JOB="${WORKER_JOB:-worker-default}"\n'
        'MIGRATE_JOB="${MIGRATE_JOB:-migrate-default}"\n'
        'ACR_NAME="${ACR_NAME:-registrydefault}"\n'
    )
    for name in deployment_audit_config.DEPLOY_NAMES.values():
        monkeypatch.delenv(name, raising=False)

    config = deployment_audit_config.load_config("production", root=tmp_path)

    assert config == {
        "resource_group": "rg-default",
        "core_app": "core-default",
        "worker_job": "worker-default",
        "migrate_job": "migrate-default",
        "registry": "registrydefault",
        "database_schema": "cortex",
    }


def test_load_config_reads_explicit_nonproduction_parameters(tmp_path: Path) -> None:
    """Environment nonproduction menerima file audit lokal dengan field yang didukung."""

    expected = {**_required_config(), "location": "indonesiacentral"}
    _write_config(tmp_path, "validation", expected)

    config = deployment_audit_config.load_config("validation", root=tmp_path)

    assert config["resource_group"] == expected["resource_group"]
    assert config["location"] == "indonesiacentral"
    assert config["database_schema"] == "cortex"


@pytest.mark.parametrize(
    "config",
    [
        {**_required_config(), "unexpected": "field"},
        {**_required_config(), "password": "must-not-echo"},
        {**_required_config(), "location": "line-one\nline-two"},
        {**_required_config(), "registry": "postgresql://user:secret@db/app"},
        {**_required_config(), "location": 42},
        {**_required_config(), "worker_job": ""},
    ],
)
def test_load_config_rejects_unknown_secret_or_invalid_values(
    tmp_path: Path, config: dict[str, object]
) -> None:
    """Parameter asing, rahasia, URL, newline, tipe salah, dan resource kosong ditolak."""

    _write_config(tmp_path, "validation", config)

    with pytest.raises(deployment_audit_config.AuditError) as error:
        deployment_audit_config.load_config("validation", root=tmp_path)

    assert "must-not-echo" not in str(error.value)
    assert "postgresql://" not in str(error.value)


def test_load_config_requires_explicit_nonproduction_file(tmp_path: Path) -> None:
    """Environment selain production gagal tertutup jika parameter audit tidak tersedia."""

    with pytest.raises(deployment_audit_config.AuditError, match="Siapkan infra/azure"):
        deployment_audit_config.load_config("validation", root=tmp_path)


@pytest.mark.parametrize("failure", ["stderr", "timeout"])
def test_azure_json_hides_cli_stderr_and_timeout_details(
    monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    """Kegagalan Azure CLI memberi pesan umum tanpa menampilkan stderr atau detail timeout."""

    def fail_run(*args, **kwargs):
        """Mensimulasikan kegagalan Azure CLI tanpa akses jaringan."""

        if failure == "timeout":
            raise deployment_audit_config.subprocess.TimeoutExpired(
                args[0], kwargs["timeout"], output="stdout-secret", stderr="stderr-secret"
            )
        return SimpleNamespace(returncode=1, stdout="", stderr="stderr-secret")

    monkeypatch.setattr(deployment_audit_config.subprocess, "run", fail_run)

    with pytest.raises(deployment_audit_config.AuditError) as error:
        deployment_audit_config.azure_json(["resource", "list"])

    assert "stderr-secret" not in str(error.value)
    assert "stdout-secret" not in str(error.value)


def test_azure_json_hides_invalid_json_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    """Respons JSON rusak menghasilkan kesalahan umum tanpa membocorkan isi respons."""

    monkeypatch.setattr(
        deployment_audit_config.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="provider-secret", stderr=""),
    )

    with pytest.raises(deployment_audit_config.AuditError) as error:
        deployment_audit_config.azure_json(["resource", "list"])

    assert "provider-secret" not in str(error.value)


def test_azure_projections_exclude_secret_values_and_connection_details() -> None:
    """Proyeksi menolak nilai secret dan koneksi sambil mengizinkan nama env KEDA."""

    for query in (deployment_audit.CORE_QUERY, deployment_audit.JOB_QUERY):
        assert "value:value" not in query
        assert "secret.value" not in query
        assert "connectionString" not in query
        assert "databaseUrl" not in query
        assert "metadata.connection" not in query

    assert "env:env[].{name:name,secretRef:secretRef}" in deployment_audit.CORE_QUERY
    assert "env:env[].{name:name,secretRef:secretRef}" in deployment_audit.JOB_QUERY


def test_database_audit_passes_credential_via_stdin_not_argv(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """URL database hanya dikirim pada stdin proses Docker dan tidak masuk keluaran."""

    secret_url = "postgresql://audit-user:database-secret@db.internal:5432/app"
    captured: dict[str, object] = {}
    monkeypatch.setenv("DATABASE_URL", secret_url)
    monkeypatch.setattr(
        database_audit.sys,
        "argv",
        ["database_audit.py", "--environment", "validation", "--source", "environment"],
    )
    monkeypatch.setattr(database_audit, "load_config", lambda environment: {"database_schema": "cortex"})
    monkeypatch.setattr(
        database_audit,
        "save_report",
        lambda kind, payload: ROOT / "diagnostics" / "database-audit-test.json",
    )

    def run(command, **kwargs):
        """Menangkap argumen dan stdin proses Docker tiruan."""

        captured["command"] = command
        captured["stdin"] = kwargs["input"]
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"migration_heads": {"cortex": ["head"]}, "tables": [], "buckets": []}),
            stderr="",
        )

    monkeypatch.setattr(database_audit.subprocess, "run", run)

    assert database_audit.main() == 0
    output = capsys.readouterr().out
    assert secret_url in captured["stdin"]
    assert secret_url not in " ".join(captured["command"])
    assert "database-secret" not in output


def test_database_audit_hides_docker_error_details(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Kegagalan Docker tidak menampilkan stderr atau URL database kepada operator."""

    secret_url = "postgresql://audit-user:database-secret@db.internal:5432/app"
    monkeypatch.setenv("DATABASE_URL", secret_url)
    monkeypatch.setattr(database_audit.sys, "argv", ["database_audit.py", "--source", "environment"])
    monkeypatch.setattr(database_audit, "load_config", lambda environment: {"database_schema": "cortex"})
    monkeypatch.setattr(
        database_audit.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=1, stdout="", stderr=f"failed with {secret_url}"
        ),
    )

    assert database_audit.main() == 1
    output = capsys.readouterr().err
    assert "Audit Docker gagal" in output
    assert "database-secret" not in output


def test_database_reader_error_does_not_echo_connection_secret(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Reader menyembunyikan exception koneksi dan tetap dapat diuji tanpa asyncpg lokal."""

    secret_url = "postgresql://audit-user:database-secret@db.internal:5432/app"
    asyncpg_stub = types.ModuleType("asyncpg")

    async def fail_connect(*args, **kwargs):
        """Menghasilkan error yang memuat koneksi hanya untuk menguji redaksi."""

        raise RuntimeError(f"connection failed: {secret_url} bearer-secret")

    asyncpg_stub.connect = fail_connect
    monkeypatch.setitem(sys.modules, "asyncpg", asyncpg_stub)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"database_url": secret_url, "schema": "cortex"})))
    reader_path = ROOT / "scripts" / "tools" / "database_audit_reader.py"

    with pytest.raises(SystemExit) as exit_error:
        runpy.run_path(str(reader_path), run_name="__main__")

    assert exit_error.value.code == 1
    error_output = capsys.readouterr().err
    assert "Audit database gagal" in error_output
    assert "database-secret" not in error_output
    assert "bearer-secret" not in error_output
