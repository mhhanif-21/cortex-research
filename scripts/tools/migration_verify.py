"""Memverifikasi namespace, hak layanan, dan snapshot data melalui transaksi read-only."""

import argparse
import json
import subprocess
import sys

from database_audit import database_url
from deployment_audit_config import AuditError, ROOT, load_config, save_report
from persistence.cortex_namespace import HEAD, ROLES, TABLES


def validate_report(report: dict, baseline: dict | None = None) -> None:
    """Menolak schema, role, constraint, atau data yang tidak sesuai kontrak namespace."""
    if report.get("schema") != "cortex" or report.get("migration_heads", {}).get("cortex") != [HEAD]:
        raise AuditError("Namespace Cortex atau Alembic head belum sesuai.")
    tables = {row["tablename"]: row for row in report.get("tables", [])}
    if not set(TABLES) <= set(tables) or any(not tables[name]["rowsecurity"] for name in TABLES):
        raise AuditError("Inventaris tabel atau RLS Cortex belum lengkap.")
    roles = {row["rolname"]: row for row in report.get("service_roles", [])}
    if not set((*ROLES, "cortex_keda")) <= set(roles):
        raise AuditError("Role layanan Cortex belum lengkap.")
    flags = ("rolsuper", "rolbypassrls", "rolcanlogin", "rolcreatedb", "rolcreaterole", "rolinherit", "rolreplication")
    if any(row.get(flag, True) for row in roles.values() for flag in flags):
        raise AuditError("Role layanan Cortex memiliki hak berlebih.")
    if report.get("foreign_table_access"):
        raise AuditError("Role layanan Cortex dapat mengakses tabel milik schema lain; periksa grants bersama.")
    constraints = report.get("constraints", [])
    if not constraints or any(not row["convalidated"] for row in constraints):
        raise AuditError("Constraint Cortex belum tervalidasi.")
    grants = {(row["grantee"], row["table_name"], row["privilege_type"]) for row in report.get("grants", [])}
    for role in ROLES:
        if any((role, name, privilege) not in grants for name in TABLES for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE")):
            raise AuditError("Grants layanan Cortex belum lengkap.")
    if ("cortex_keda", "job_queue", "SELECT") not in grants:
        raise AuditError("KEDA belum memiliki hak membaca antrean Cortex.")
    if baseline is not None:
        for key in ("counts", "identity_hashes"):
            old = baseline.get(key, {})
            new = report.get(key, {})
            if set(old) != set(TABLES) or any(old.get(name) != new.get(name) for name in TABLES):
                raise AuditError("Jumlah atau hash data berubah dari snapshot sebelum migrasi.")
        normalize = lambda rows: {(row["table_name"], row["conname"], row["contype"], row.get("referenced_table")) for row in rows}
        if normalize(baseline.get("constraints", [])) != normalize(constraints):
            raise AuditError("Relasi atau constraint berubah dari snapshot sebelum migrasi.")


def main() -> int:
    """Membaca konfigurasi lokal dan kredensial lewat stdin tanpa mengeksekusi migrasi."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", default="production")
    parser.add_argument("--source", choices=("azure", "environment"), default="azure")
    parser.add_argument("--baseline")
    args = parser.parse_args()
    try:
        config = load_config(args.environment)
        if config["database_schema"] != "cortex":
            raise AuditError("Konfigurasi production harus memakai database_schema cortex.")
        baseline = None
        if args.baseline:
            path = (ROOT / args.baseline).resolve()
            if ROOT not in path.parents:
                raise AuditError("Snapshot harus berada di dalam folder proyek.")
            baseline = json.loads(path.read_text(encoding="utf-8"))
        request = {"database_url": database_url(config, args.source), "schema": "cortex"}
        command = ["docker", "run", "--rm", "-i", "-e", "PYTHONPATH=/workspace", "-v", f"{ROOT}:/workspace:ro", "-w", "/workspace", "python:3.12-slim", "bash", "-c", "pip install --quiet -c /workspace/requirements.lock asyncpg >/dev/null && python scripts/tools/database_audit_reader.py"]
        result = subprocess.run(command, input=json.dumps(request), capture_output=True, text=True, timeout=180)
        if result.returncode:
            raise AuditError("Pemeriksaan namespace gagal; periksa Docker dan akses database.")
        report = json.loads(result.stdout)
        validate_report(report, baseline)
        report["environment"] = args.environment
        report["baseline_compared"] = baseline is not None
        path = save_report("migration-verify", report)
        print(f"[namespace] head={HEAD} tables={len(TABLES)} baseline_compared={baseline is not None} path={path.relative_to(ROOT)}")
        return 0
    except (AuditError, ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as error:
        message = str(error) if isinstance(error, AuditError) else "Pemeriksaan namespace tidak selesai; periksa konfigurasi dan snapshot."
        print(f"[namespace] {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
