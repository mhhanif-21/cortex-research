"""Inventaris Azure dengan proyeksi allowlist tanpa perubahan resource atau pembacaan secret."""

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from deployment_audit_config import AuditError, azure_json, load_config, save_report


CORE_QUERY = (
    "{name:name,id:id,location:location,environmentId:properties.environmentId,identity:identity,"
    "ingress:properties.configuration.ingress.{fqdn:fqdn,targetPort:targetPort,external:external,traffic:traffic},"
    "revisionMode:properties.configuration.activeRevisionsMode,scale:properties.template.scale,"
    "containers:properties.template.containers[].{name:name,image:image,resources:resources,probes:probes,"
    "env:env[].{name:name,secretRef:secretRef}},"
    "registries:properties.configuration.registries[].{server:server,identity:identity},"
    "secretRefs:properties.configuration.secrets[].{name:name,keyVaultUrl:keyVaultUrl,identity:identity}}"
)
JOB_QUERY = (
    "{name:name,id:id,location:location,environmentId:properties.environmentId,identity:identity,"
    "triggerType:properties.configuration.triggerType,timeout:properties.configuration.replicaTimeout,"
    "retryLimit:properties.configuration.replicaRetryLimit,"
    "scale:properties.configuration.eventTriggerConfig.scale.{minExecutions:minExecutions,maxExecutions:maxExecutions,"
    "pollingInterval:pollingInterval,rules:rules[].{name:name,type:type,"
    "metadata:metadata.{query:query,connectionFromEnv:connectionFromEnv,targetQueryValue:targetQueryValue}}},"
    "containers:properties.template.containers[].{name:name,image:image,resources:resources,"
    "env:env[].{name:name,secretRef:secretRef}}}"
)


def collect(environment: str, config: dict) -> dict:
    """Mengumpulkan metadata Azure terpilih dan menandai pembacaan yang tidak tersedia."""
    group = config["resource_group"]
    queries = {
        "resources": ["resource", "list", "-g", group, "--query", "[].{name:name,id:id,type:type,location:location}"],
        "core": ["containerapp", "show", "-g", group, "-n", config["core_app"], "--query", CORE_QUERY],
        "revisions": ["containerapp", "revision", "list", "-g", group, "-n", config["core_app"], "--query", "[].{name:name,active:properties.active,health:properties.healthState,trafficWeight:properties.trafficWeight,created:properties.createdTime,images:properties.template.containers[].image}"],
        "worker": ["containerapp", "job", "show", "-g", group, "-n", config["worker_job"], "--query", JOB_QUERY],
        "migration": ["containerapp", "job", "show", "-g", group, "-n", config["migrate_job"], "--query", JOB_QUERY],
        "worker_executions": ["containerapp", "job", "execution", "list", "-g", group, "-n", config["worker_job"], "--query", "sort_by(@,&properties.startTime)[-10:].{name:name,status:properties.status,start:properties.startTime,end:properties.endTime}"],
        "migration_executions": ["containerapp", "job", "execution", "list", "-g", group, "-n", config["migrate_job"], "--query", "sort_by(@,&properties.startTime)[-5:].{name:name,status:properties.status,start:properties.startTime,end:properties.endTime}"],
    }
    report = {"environment": environment, "checked_at": datetime.now(timezone.utc).isoformat(), "config": config, "errors": {}}
    with ThreadPoolExecutor(max_workers=3) as executor:
        pending = {name: executor.submit(azure_json, args) for name, args in queries.items()}
        for name, future in pending.items():
            try:
                report[name] = future.result()
            except AuditError as exc:
                report["errors"][name] = str(exc)
    resources = report.get("resources", [])
    groups = [item["id"].split("/providers/")[0] for item in resources if "/providers/" in item["id"]]
    if groups:
        try:
            report["role_assignments"] = azure_json(["role", "assignment", "list", "--scope", groups[0], "--include-inherited", "--query", "[].{principalId:principalId,principalType:principalType,role:roleDefinitionName,scope:scope}"])
        except AuditError as exc:
            report["errors"]["role_assignments"] = str(exc)
    report["shared_resource_ownership"] = "unknown_until_owner_confirmation"
    return report


def main() -> int:
    """Menulis inventaris tersensor dan gagal eksplisit jika pembacaan wajib tidak lengkap."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", default="production")
    arguments = parser.parse_args()
    try:
        config = load_config(arguments.environment)
        report = collect(arguments.environment, config)
        path = save_report("azure-audit", report)
        print(f"[audit] path={path.relative_to(path.parents[1])} resources={len(report.get('resources', []))} errors={len(report['errors'])}")
        for component, reason in report["errors"].items():
            print(f"[audit] {component}: {reason}", file=sys.stderr)
        return 1 if report["errors"] else 0
    except AuditError as exc:
        print(f"[audit] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
