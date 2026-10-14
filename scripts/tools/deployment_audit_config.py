"""Konfigurasi nonrahasia dan keluaran aman untuk audit deployment read-only."""

import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from deployment_environment import DeploymentConfigurationError, load_deployment_environment


ROOT = Path(__file__).resolve().parents[2]
FIELDS = {"resource_group", "core_app", "worker_job", "migrate_job", "registry", "location", "database_schema"}
DEPLOY_NAMES = {"resource_group": "RESOURCE_GROUP", "core_app": "CORE_APP", "worker_job": "WORKER_JOB", "migrate_job": "MIGRATE_JOB", "registry": "ACR_NAME"}


class AuditError(RuntimeError):
    """Kegagalan audit dengan pesan yang tidak memuat nilai rahasia."""


def redact(value: str) -> str:
    """Menghapus connection string, bearer, JWT, dan pasangan kredensial dari pesan."""
    value = re.sub(r"postgres(?:ql)?://[^\s\"']+", "[DATABASE_URL_REDACTED]", value, flags=re.I)
    value = re.sub(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+", "[JWT_REDACTED]", value)
    value = re.sub(r"(?i)(bearer\s+)\S+", r"\1[REDACTED]", value)
    return re.sub(r"(?i)((?:password|token|secret|api[_-]?key|access[_-]?key)\s*[=:]\s*)[^\s,;]+", r"\1[REDACTED]", value)


def load_config(environment: str, root: Path = ROOT) -> dict[str, str]:
    """Memuat parameter audit eksplisit atau default production dari skrip yang sudah ada."""
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", environment):
        raise AuditError("Nama environment tidak valid.")
    path = root / "infra" / "azure" / f"{environment}.audit.local.json"
    if path.exists():
        try:
            config = json.loads(path.read_text())
        except (ValueError, OSError) as exc:
            raise AuditError("File parameter audit tidak dapat dibaca.") from exc
        if not isinstance(config, dict) or set(config).difference(FIELDS):
            raise AuditError("Parameter audit hanya boleh berisi field nonrahasia yang didukung.")
    elif (root / "infra" / "azure" / f"{environment}.deployment.local.json").exists():
        try:
            config = {key: value for key, value in load_deployment_environment(environment, root=root).items() if key in FIELDS}
        except DeploymentConfigurationError as exc:
            raise AuditError(str(exc)) from exc
    elif environment == "production":
        source = (root / "scripts" / "deploy.sh").read_text()
        config = {}
        for key, name in DEPLOY_NAMES.items():
            match = re.search(rf'^{name}="\$\{{{name}:-([^}}]+)\}}"', source, re.M)
            config[key] = os.getenv(name) or (match.group(1) if match else "")
        if not all(config.values()):
            config = {key: value for key, value in load_deployment_environment(environment, root=root).items() if key in FIELDS}
    else:
        raise AuditError(f"Siapkan infra/azure/{environment}.audit.local.json dari audit.example.json.")
    if any(not isinstance(value, str) or "\n" in value or "://" in value for value in config.values()):
        raise AuditError("Parameter audit harus berupa nama resource nonrahasia.")
    if any(not config.get(key) for key in DEPLOY_NAMES):
        raise AuditError("Resource group, API, worker, migrasi, dan registry wajib dikonfigurasi.")
    config.setdefault("database_schema", "cortex")
    return config


def azure_json(arguments: list[str]):
    """Menjalankan Azure CLI read-only tanpa meneruskan stderr mentah ke pengguna."""
    try:
        result = subprocess.run(["az", *arguments, "-o", "json"], capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AuditError("Azure CLI tidak tersedia atau melewati batas waktu.") from exc
    if result.returncode:
        raise AuditError("Azure menolak pembacaan; periksa sesi login dan izin Reader pada resource target.")
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise AuditError("Respons Azure bukan JSON yang valid.") from exc


def save_report(kind: str, payload: dict) -> Path:
    """Menyimpan laporan allowlist di diagnostics yang diabaikan Git."""
    folder = ROOT / "diagnostics"
    folder.mkdir(exist_ok=True)
    path = folder / f"{kind}-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.json"
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return path
