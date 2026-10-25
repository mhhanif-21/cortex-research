"""Kontrak CI lokal dan deployment production melalui orkestrator proyek."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_ci_never_deploys_or_provisions_production_automatically() -> None:
    """CI menjalankan gate tanpa kredensial cloud atau perintah mutasi resource."""
    source = (ROOT / ".github/workflows/ci.yml").read_text()
    for forbidden in ("make deploy", "azure/login", "id-token: write", "deployment sub create"):
        assert forbidden not in source
    assert "contents: read" in source
    assert not (ROOT / ".github/workflows/deploy-validation.yml").exists()


def test_ci_covers_infra_browser_and_line_limits() -> None:
    """CI meliputi komposisi infra, batas baris, dan kompilasi transport browser."""
    source = (ROOT / ".github/workflows/ci.yml").read_text()
    for command in (
        "make lint check-line-limits", "make test-infra",
        "make azure-validate ENV=production MODE=compile",
        "make client-web-transport-check", "make test-e2e",
    ):
        assert command in source
    assert "workflow_call:" in source


def test_release_uses_guarded_digest_orchestration() -> None:
    """Target production memakai pasangan digest dan pemeriksaan suspension existing."""
    makefile = (ROOT / "Makefile").read_text()
    orchestrator = "\n".join(path.read_text() for path in (ROOT / "scripts/tools").glob("release_*.py"))
    assert "ENV ?= production" in makefile
    assert 'scripts/deploy.sh release --environment "$(ENV)" --release "$(RELEASE)"' in makefile
    assert "cortexOperationState" in orchestrator
    assert "sha256" in orchestrator


def test_validation_environment_tools_and_make_targets_are_removed() -> None:
    """Tool, target, dan konfigurasi validation tidak diperlukan alur proyek."""
    makefile = (ROOT / "Makefile").read_text()
    for target in ("validation-provision:", "validation-database:", "validation-database-verify:"):
        assert target not in makefile
    for name in ("validation_provision.py", "validation_database.py"):
        assert not (ROOT / "scripts/tools" / name).exists()
    assert "ENV=validation" not in (ROOT / ".github/workflows/ci.yml").read_text()
    assert "param environmentTag string = 'production'" in (ROOT / "infra/azure/main.bicep").read_text()


def test_executable_contract_and_release_inputs_do_not_depend_on_docs() -> None:
    """Kontrak executable tersedia pada area kode dan docs bukan mount atau target runtime."""
    canonical = ROOT / "contracts/openapi/core-v1.yaml"
    assert canonical.is_file()
    reader = (ROOT / "core-service/tests/test_openapi_contract.py").read_text()
    assert "contracts/openapi/core-v1.yaml" in reader
    assert "docs/design/" not in reader
    makefile = (ROOT / "Makefile").read_text()
    assert "exc-format-" not in makefile
    assert "/docs/research" not in makefile
    assert "./docs:" not in (ROOT / "docker-compose.yml").read_text()
