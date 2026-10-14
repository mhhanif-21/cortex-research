"""Verifikasi laporan namespace menolak hak berlebih dan perbedaan snapshot data."""

from copy import deepcopy

import pytest

from deployment_audit_config import AuditError
from migration_verify import validate_report
from persistence.cortex_namespace import HEAD, ROLES, TABLES


def report():
    """Menyusun metadata uji lengkap tanpa kredensial atau isi data pengguna."""
    flags = ("rolsuper", "rolbypassrls", "rolcanlogin", "rolcreatedb", "rolcreaterole", "rolinherit", "rolreplication")
    return {
        "schema": "cortex", "migration_heads": {"cortex": [HEAD]},
        "tables": [{"tablename": name, "rowsecurity": True} for name in TABLES],
        "service_roles": [{"rolname": name, **dict.fromkeys(flags, False)} for name in (*ROLES, "cortex_keda")],
        "constraints": [{"table_name": "papers", "conname": "papers_pkey", "contype": "p", "convalidated": True}],
        "grants": [{"grantee": role, "table_name": name, "privilege_type": privilege} for role in ROLES for name in TABLES for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE")]
            + [{"grantee": "cortex_keda", "table_name": "job_queue", "privilege_type": "SELECT"}],
        "counts": dict.fromkeys(TABLES, 0), "identity_hashes": dict.fromkeys(TABLES, "empty"),
    }


def test_complete_namespace_and_unchanged_snapshot_pass():
    """Inventaris lengkap dan snapshot identik dapat diterima."""
    value = report()
    validate_report(value, deepcopy(value))


@pytest.mark.parametrize("fault", ("head", "role", "rls", "grant", "count", "hash", "constraint", "foreign_access"))
def test_invalid_namespace_or_changed_snapshot_is_rejected(fault):
    """Kesalahan schema, hak layanan, dan perubahan data menggagalkan verifikasi."""
    value = report()
    before = deepcopy(value)
    if fault == "head":
        value["migration_heads"]["cortex"] = ["old"]
    elif fault == "role":
        value["service_roles"][0]["rolsuper"] = True
    elif fault == "rls":
        value["tables"][0]["rowsecurity"] = False
    elif fault == "grant":
        value["grants"].pop()
    elif fault == "count":
        value["counts"]["papers"] = 1
    elif fault == "hash":
        value["identity_hashes"]["papers"] = "changed"
    elif fault == "foreign_access":
        value["foreign_table_access"] = [{"rolname": "cortex_api", "schema_name": "recall", "table_name": "notes"}]
    else:
        value["constraints"][0]["convalidated"] = False
    with pytest.raises(AuditError):
        validate_report(value, before)
