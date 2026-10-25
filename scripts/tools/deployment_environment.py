"""Konfigurasi deployment production nonrahasia dengan pemeriksaan identitas eksplisit."""

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
PRODUCTION_DEFAULTS = {
    "resource_group": "cortex-research-prod-rg",
    "core_app": "cortex-core",
    "worker_job": "cortex-worker",
    "migrate_job": "cortex-migrate",
    "registry": "cortexresearchprodrgacrithrpgh",
}
OVERRIDES = dict(zip(PRODUCTION_DEFAULTS, (
    "RESOURCE_GROUP", "CORE_APP", "WORKER_JOB", "MIGRATE_JOB", "ACR_NAME",
)))
OPTIONAL_FIELDS = {
    "location", "database_schema", "key_vault", "core_api_url", "supabase_url",
    "android_application_id", "supabase_anon_key_secret_name",
    "android_signing_config", "supabase_anon_key_file",
}


class DeploymentConfigurationError(RuntimeError):
    """Kesalahan konfigurasi yang tidak mengungkapkan nilai parameter."""


def load_deployment_environment(environment: str, root: Path = ROOT) -> dict[str, str]:
    """Memuat resource production dan menolak environment lain sebelum membaca konfigurasi."""
    if environment != "production":
        raise DeploymentConfigurationError("Hanya environment production yang didukung.")
    path = root / "infra" / "azure" / f"{environment}.deployment.local.json"
    if path.exists():
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise DeploymentConfigurationError("Parameter deployment tidak dapat dibaca.") from exc
    else:
        config = {key: os.getenv(OVERRIDES[key]) or value for key, value in PRODUCTION_DEFAULTS.items()}
    if not isinstance(config, dict) or set(config) - (set(PRODUCTION_DEFAULTS) | OPTIONAL_FIELDS):
        raise DeploymentConfigurationError("Parameter deployment hanya menerima field nonrahasia yang didukung.")
    if any(not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value for value in config.values()):
        raise DeploymentConfigurationError("Parameter deployment harus berupa teks nonkosong.")
    if not all(config.get(key) for key in PRODUCTION_DEFAULTS):
        raise DeploymentConfigurationError("Identitas API, worker, migrasi, registry, dan resource group wajib tersedia.")
    for key, value in config.items():
        if key.endswith("_url"):
            parsed = urlsplit(value)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise DeploymentConfigurationError("URL deployment harus HTTPS tanpa kredensial atau query.")
        elif key.endswith("_file") or key == "android_signing_config":
            candidate = Path(value)
            if candidate.is_absolute() or not (root.resolve() in (root / candidate).resolve().parents):
                raise DeploymentConfigurationError("Path konfigurasi harus berada di dalam proyek.")
        elif not re.fullmatch(r"[A-Za-z0-9_.-]+", value):
            raise DeploymentConfigurationError("Nama resource deployment tidak valid.")
    config.setdefault("database_schema", "cortex")
    return config
