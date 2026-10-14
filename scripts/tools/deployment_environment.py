"""Konfigurasi deployment nonrahasia dengan identitas terpisah per environment."""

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
    """Memuat identitas eksplisit tanpa fallback production untuk environment lain."""
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", environment):
        raise DeploymentConfigurationError("Nama environment tidak valid.")
    path = root / "infra" / "azure" / f"{environment}.deployment.local.json"
    if path.exists():
        try:
            config = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise DeploymentConfigurationError("Parameter deployment tidak dapat dibaca.") from exc
    elif environment == "production":
        config = {key: os.getenv(OVERRIDES[key]) or value for key, value in PRODUCTION_DEFAULTS.items()}
    else:
        raise DeploymentConfigurationError(
            f"Siapkan infra/azure/{environment}.deployment.local.json dari deployment.example.json."
        )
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
