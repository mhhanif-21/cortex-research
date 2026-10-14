"""Release-gate checks for isolated, manual Azure migration execution."""

from pathlib import Path
import re


_AZURE_ROOT = Path(__file__).parents[1]
_WORKLOADS = _AZURE_ROOT / "modules" / "workloads.bicep"
_MAIN = _AZURE_ROOT / "main.bicep"


def test_migration_job_is_manual_bounded_and_uses_the_release_core_image() -> None:
    """Migration executes Alembic head explicitly and cannot run on API startup."""
    source = _WORKLOADS.read_text(encoding="utf-8")
    match = re.search(
        r"resource migrationJob .*?\n}\n\n// Bootstrap",
        source,
        re.DOTALL,
    )
    assert match is not None
    migration = match.group(0)
    assert "triggerType: 'Manual'" in migration
    assert "replicaRetryLimit: 0" in migration
    assert "parallelism: 1" in migration
    assert "replicaCompletionCount: 1" in migration
    assert "image: '${acrLoginServer}/${coreImageRepository}@${coreImageDigest}'" in migration
    assert "command: ['alembic']" in migration
    assert "args: ['upgrade', 'head']" in migration
    assert "secretRef: 'database-url'" in migration
    assert "secrets: workloadSecrets" in migration
    assert "keyVaultUrl: '${keyVaultUri}secrets/database-url'" in source
    assert "OWNER_BOOTSTRAP_USER_ID" not in migration


def test_owner_bootstrap_remains_a_separate_optional_manual_job() -> None:
    """Migration deployment does not activate owner bootstrap configuration."""
    source = _WORKLOADS.read_text(encoding="utf-8")
    assert "resource migrationJob 'Microsoft.App/jobs@2024-03-01' = if (deployWorkloads)" in source
    assert "resource ownerBootstrapJob 'Microsoft.App/jobs@2024-03-01' = if (deployOwnerBootstrapJob)" in source
    assert "deployOwnerBootstrapJob: deployOwnerBootstrapJob" in _MAIN.read_text(encoding="utf-8")


def test_environment_parameters_expose_nonsecret_origin_and_bucket_configuration() -> None:
    """Setiap parameter deployment dapat menentukan CORS dan bucket tanpa secret."""
    main = _MAIN.read_text(encoding="utf-8")
    workload = _WORKLOADS.read_text(encoding="utf-8")
    assert "param corsAllowedOrigins array = []" in main
    assert "param reportAssetBucket string = 'private-report-assets'" in main
    assert "value: join(corsAllowedOrigins, ',')" in workload
    assert "value: reportAssetBucket" in workload
