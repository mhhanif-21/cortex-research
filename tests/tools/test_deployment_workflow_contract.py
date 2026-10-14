"""Kontrak izin dan pemicu workflow deployment validation yang terisolasi."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_deployment_is_manual_main_only_and_protected() -> None:
    """Deployment hanya dijalankan manual dari main melalui environment validation."""
    source = (ROOT / ".github/workflows/deploy-validation.yml").read_text()
    assert "workflow_dispatch:" in source
    assert "pull_request:" not in source
    assert "github.ref == 'refs/heads/main'" in source
    assert "environment: validation" in source
    assert "needs: verify" in source
    assert "cancel-in-progress: false" in source
    assert "secrets: inherit" not in source
    assert "id-token: write" in source.split("  release:", 1)[1]
    assert "id-token: write" not in source.split("  release:", 1)[0]
    assert "azure/login@v2" in source
    assert "AZURE_CLIENT_SECRET" not in source
    assert "ENV=validation" in source
    assert source.index("Validate release identifier") < source.index("Authenticate with federated identity")
    assert "deployment sub create" not in source


def test_ci_covers_infra_browser_and_line_limits() -> None:
    """CI meliputi komposisi infra, batas baris, dan kompilasi transport browser."""
    source = (ROOT / ".github/workflows/ci.yml").read_text()
    for command in ("make lint check-line-limits", "make test-infra", "MODE=compile", "make client-web-transport-check", "make test-e2e"):
        assert command in source
    assert "workflow_call:" in source


def test_release_workflow_uses_guarded_digest_orchestration() -> None:
    """Workflow melewati orkestrasi yang memeriksa suspension dan menyimpan digest pasangan."""
    workflow = (ROOT / ".github/workflows/deploy-validation.yml").read_text()
    makefile = (ROOT / "Makefile").read_text()
    orchestrator = "\n".join(path.read_text() for path in (ROOT / "scripts/tools").glob("release_*.py"))
    assert 'make deploy ENV=validation RELEASE="$RELEASE_ID"' in workflow
    assert 'scripts/deploy.sh release --environment "$(ENV)" --release "$(RELEASE)"' in makefile
    assert "cortexOperationState" in orchestrator
    assert "sha256" in orchestrator
