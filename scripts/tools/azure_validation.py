"""Validasi Bicep dan perkiraan perubahan Azure tanpa penerapan resource."""

import argparse
import subprocess
import sys

from deployment_audit_config import ROOT, AuditError, azure_json, load_config, save_report


def main() -> int:
    """Mengompilasi template atau memeriksa parameter environment yang disiapkan operator."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", default="validation")
    parser.add_argument("--mode", choices=("compile", "validate", "what-if"), default="what-if")
    arguments = parser.parse_args()
    try:
        if arguments.mode == "compile":
            folder = ROOT / "diagnostics"
            folder.mkdir(exist_ok=True)
            command = ["docker", "run", "--rm", "-v", f"{ROOT}:/workspace", "-w", "/workspace", "-e", "AZURE_CONFIG_DIR=/workspace/diagnostics/bicep-cli", "mcr.microsoft.com/azure-cli:latest", "az", "bicep", "build", "--file", "infra/azure/main.bicep", "--outfile", "diagnostics/azure-template.json"]
            result = subprocess.run(command, capture_output=True, text=True, timeout=180)
            if result.returncode:
                raise AuditError("Kompilasi Bicep gagal; periksa Docker, akses registry, dan template.")
            print("[validate] compiled=diagnostics/azure-template.json")
            return 0
        config = load_config(arguments.environment)
        parameters = ROOT / "infra" / "azure" / f"{arguments.environment}.local.bicepparam"
        if not parameters.exists() or not config.get("location"):
            raise AuditError(f"Siapkan infra/azure/{arguments.environment}.local.bicepparam dan location pada parameter audit.")
        query = "changes[].{changeType:changeType,resourceId:resourceId}" if arguments.mode == "what-if" else "{state:properties.provisioningState}"
        result = azure_json(["deployment", "sub", arguments.mode, "--location", config["location"], "--template-file", str(ROOT / "infra" / "azure" / "main.bicep"), "--parameters", str(parameters), "--query", query])
        path = save_report("azure-validation", {"environment": arguments.environment, "mode": arguments.mode, "result": result})
        print(f"[validate] path={path.relative_to(ROOT)} mode={arguments.mode}")
        return 0
    except (AuditError, OSError, subprocess.TimeoutExpired) as exc:
        message = str(exc) if isinstance(exc, AuditError) else "Validasi belum selesai; periksa runtime operator."
        print(f"[validate] {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
