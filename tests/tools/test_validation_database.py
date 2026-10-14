"""Memastikan identitas database validation aman untuk endpoint Supabase pooler."""

from __future__ import annotations

from pathlib import Path

import pytest

from validation_database import ValidationDatabaseError, compare_environment_files


def _write_environment(path: Path, database_url: str) -> Path:
    """Membuat file environment sementara tanpa menampilkan URL koneksi."""
    path.write_text(f"DATABASE_URL={database_url}\n", encoding="utf-8")
    return path


def test_same_project_direct_and_pooler_endpoints_are_rejected(tmp_path: Path) -> None:
    """URL direct dan pooler dengan project ref sama dianggap satu target."""
    project_ref = "projectref1234567890"
    production = _write_environment(
        tmp_path / "production.env",
        f"postgresql://postgres:prod-password@db.{project_ref}.supabase.co:5432/postgres",
    )
    validation = _write_environment(
        tmp_path / "validation.env",
        f"postgresql://postgres.{project_ref}:validation-password@aws-0-us-east-1.pooler.supabase.com:6543/postgres",
    )

    with pytest.raises(ValidationDatabaseError):
        compare_environment_files(production, validation)


def test_different_projects_on_shared_pooler_host_are_distinct(tmp_path: Path) -> None:
    """Username pooler membedakan project pada host, port, dan database bersama."""
    production = _write_environment(
        tmp_path / "production.env",
        "postgresql://postgres.prodprojectref12345:secret-a@aws-0-us-east-1.pooler.supabase.com:6543/postgres",
    )
    validation = _write_environment(
        tmp_path / "validation.env",
        "postgresql://postgres.validprojectref12345:secret-b@aws-0-us-east-1.pooler.supabase.com:6543/postgres",
    )

    compare_environment_files(production, validation)


def test_same_endpoint_with_changed_database_role_is_rejected(tmp_path: Path) -> None:
    """Pergantian role tidak membuat database pada endpoint sama menjadi terpisah."""
    production = _write_environment(
        tmp_path / "production.env",
        "postgresql://cortex_owner:prod-secret@db.internal.example:5432/cortex",
    )
    validation = _write_environment(
        tmp_path / "validation.env",
        "postgresql://cortex_reader:validation-secret@db.internal.example:5432/cortex",
    )

    with pytest.raises(ValidationDatabaseError) as error:
        compare_environment_files(production, validation)

    assert "prod-secret" not in str(error.value)
    assert "validation-secret" not in str(error.value)
    assert "db.internal.example" not in str(error.value)


def test_dotted_non_supabase_roles_cannot_override_endpoint_identity(
    tmp_path: Path,
) -> None:
    """Suffix mirip project ref pada host biasa tidak memisahkan target."""
    production = _write_environment(
        tmp_path / "production.env",
        "postgresql://role.prodprojectref12345:prod-secret@db.internal.example:5432/postgres",
    )
    validation = _write_environment(
        tmp_path / "validation.env",
        "postgresql://role.validationprojectref12345:validation-secret@db.internal.example:5432/postgres",
    )

    with pytest.raises(ValidationDatabaseError) as error:
        compare_environment_files(production, validation)

    assert "prod-secret" not in str(error.value)
    assert "validation-secret" not in str(error.value)
