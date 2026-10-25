"""Peluncur audit database Docker dengan kredensial hanya melalui stdin proses anak."""

import argparse
import json
import os
import subprocess
import sys
from urllib.parse import urlsplit

from deployment_audit_config import ROOT, AuditError, azure_json, load_config, save_report


def database_url(config: dict, source: str) -> str:
    """Membaca koneksi yang disiapkan operator atau secret reference DATABASE_URL dari API aktif."""
    if source == "environment":
        value = os.getenv("DATABASE_URL", "")
        if not value:
            raise AuditError("DATABASE_URL belum tersedia pada environment proses operator.")
        return value
    references = azure_json(["containerapp", "show", "-g", config["resource_group"], "-n", config["core_app"], "--query", "{env:properties.template.containers[].env[?name=='DATABASE_URL'].secretRef,secrets:properties.configuration.secrets[].{name:name,url:keyVaultUrl}}"])
    names = {name for group in references.get("env", []) for name in group}
    urls = [entry["url"] for entry in references.get("secrets", []) if entry["name"] in names and entry.get("url")]
    if len(urls) != 1:
        raise AuditError("DATABASE_URL API belum memiliki satu Key Vault reference yang dapat diaudit.")
    parsed = urlsplit(urls[0])
    parts = parsed.path.strip("/").split("/")
    if not parsed.hostname or not parsed.hostname.endswith(".vault.azure.net") or len(parts) < 2 or parts[0] != "secrets":
        raise AuditError("Key Vault reference database tidak valid.")
    args = ["az", "keyvault", "secret", "show", "--vault-name", parsed.hostname.split(".")[0], "--name", parts[1], "--query", "value", "-o", "tsv"]
    if len(parts) == 3:
        args += ["--version", parts[2]]
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AuditError("Key Vault tidak dapat dijangkau melalui sesi operator.") from exc
    if result.returncode or not result.stdout.strip():
        raise AuditError("Izin baca secret database belum tersedia; gunakan koneksi read-only melalui environment proses.")
    return result.stdout.strip()


def main() -> int:
    """Menjalankan pembaca Docker tanpa meletakkan koneksi pada argumen atau laporan."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", default="production")
    parser.add_argument("--source", choices=("azure", "environment"), default="azure")
    arguments = parser.parse_args()
    try:
        config = load_config(arguments.environment)
        request = {"database_url": database_url(config, arguments.source), "schema": config["database_schema"]}
        command = ["docker", "run", "--rm", "-i", "-e", "PYTHONPATH=/workspace", "-v", f"{ROOT}:/workspace:ro", "-w", "/workspace", "python:3.12-slim", "bash", "-c", "pip install --quiet -c /workspace/requirements.lock asyncpg >/dev/null && python scripts/tools/database_audit_reader.py"]
        result = subprocess.run(command, input=json.dumps(request), capture_output=True, text=True, timeout=180)
        if result.returncode:
            raise AuditError("Audit Docker gagal; periksa Docker, koneksi database, dan izin metadata.")
        report = json.loads(result.stdout)
        report["environment"] = arguments.environment
        report["credential_source"] = arguments.source
        path = save_report("database-audit", report)
        heads = report["migration_heads"]
        print(f"[audit] path={path.relative_to(ROOT)} migration_heads={json.dumps(heads)} tables={len(report['tables'])} buckets={len(report['buckets'])}")
        return 0
    except (AuditError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        message = str(exc) if isinstance(exc, AuditError) else "Audit tidak selesai; periksa runtime dan konfigurasi operator."
        print(f"[audit] {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
