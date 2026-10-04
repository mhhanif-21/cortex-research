"""Adapter Azure CLI untuk mengumpulkan log dan status runtime diagnostik.

Modul membungkus pemanggilan az CLI (workspace, query log, eksekusi job, image)
dan tidak pernah mencetak nilai rahasia ke keluaran.

Traceability: OPS-OBS-001, OPS-RUN-001.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from typing import Any, Sequence


class AzureCommandError(RuntimeError):
    """Kesalahan ketika perintah az CLI gagal dijalankan."""


@dataclass
class RuntimeContext:
    """Ringkasan image dan eksekusi job terbaru pada lingkungan target."""

    core_image: str = ""
    worker_image: str = ""
    migrate_image: str = ""
    job_executions: list[dict[str, Any]] = field(default_factory=list)


def run_az(args: Sequence[str]) -> str:
    """Menjalankan perintah az CLI dan mengembalikan stdout sebagai teks."""
    completed = subprocess.run(
        ["az", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        message = completed.stderr.strip() or completed.stdout.strip()
        raise AzureCommandError(f"az {' '.join(args)} gagal: {message}")
    return completed.stdout


def _run_az_json(args: Sequence[str]) -> Any:
    """Menjalankan perintah az CLI dengan keluaran JSON dan mem-parse hasilnya."""
    output = run_az([*args, "-o", "json"]).strip()
    return json.loads(output) if output else None


def discover_workspace(resource_group: str, workspace_name: str | None = None) -> str:
    """Menemukan customerId Log Analytics dari resource group target."""
    if workspace_name:
        args = [
            "monitor", "log-analytics", "workspace", "show",
            "-g", resource_group, "-n", workspace_name, "--query", "customerId",
        ]
    else:
        args = [
            "monitor", "log-analytics", "workspace", "list",
            "-g", resource_group, "--query", "[0].customerId",
        ]
    customer_id = run_az([*args, "-o", "tsv"]).strip()
    if not customer_id:
        raise AzureCommandError(f"Tidak menemukan workspace Log Analytics di {resource_group}.")
    return customer_id


def query_logs(workspace: str, query: str) -> list[dict[str, Any]]:
    """Menjalankan query KQL dan mengembalikan daftar baris hasil."""
    payload = _run_az_json(
        ["monitor", "log-analytics", "query", "-w", workspace, "--analytics-query", query]
    )
    return payload if isinstance(payload, list) else []


def _show_image(kind: str, name: str, resource_group: str) -> str:
    """Membaca image aktif sebuah Container App atau Container Apps Job."""
    query = "properties.template.containers[0].image"
    args = ["containerapp"]
    if kind == "job":
        args.append("job")
    args += ["show", "-n", name, "-g", resource_group, "--query", query, "-o", "tsv"]
    return run_az(args).strip()


def list_job_executions(job_name: str, resource_group: str, limit: int = 10) -> list[dict[str, Any]]:
    """Mengambil eksekusi job terbaru beserta status dan waktunya."""
    query = (
        f"sort_by(@,&properties.startTime)[-{limit}:]"
        ".{name:name,status:properties.status,start:properties.startTime,end:properties.endTime}"
    )
    payload = _run_az_json(
        ["containerapp", "job", "execution", "list", "-n", job_name, "-g", resource_group, "--query", query]
    )
    return payload if isinstance(payload, list) else []


def collect_runtime_context(
    resource_group: str, core_app: str, worker_job: str, migrate_job: str
) -> RuntimeContext:
    """Mengumpulkan image aktif dan eksekusi job terbaru dari lingkungan target."""
    context = RuntimeContext()
    context.core_image = _show_image("app", core_app, resource_group)
    context.worker_image = _show_image("job", worker_job, resource_group)
    context.migrate_image = _show_image("job", migrate_job, resource_group)
    context.job_executions = list_job_executions(worker_job, resource_group)
    return context
