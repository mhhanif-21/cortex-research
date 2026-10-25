"""Mengisolasi objek Cortex beserta role layanan tanpa mengubah identitas atau data."""

from alembic import op
from persistence.cortex_namespace import ENUMS, FUNCTIONS, ROLES, PRE_ADMISSION_TABLES as TABLES

revision = "b9cortexnamespace01"
down_revision = "b8fase2runtime01"
branch_labels = None
depends_on = None


def move_objects(source: str, target: str) -> None:
    """Memindahkan objek allowlist; benturan nama menggagalkan transaksi sebelum perpindahan."""
    for name in TABLES:
        op.execute(f"""
            DO $$ BEGIN
                IF to_regclass('{source}.{name}') IS NULL THEN
                    RAISE EXCEPTION 'Objek Cortex tidak lengkap: {source}.{name}';
                END IF;
                IF to_regclass('{target}.{name}') IS NOT NULL THEN
                    RAISE EXCEPTION 'Benturan namespace: {target}.{name}';
                END IF;
            END $$;
        """)
    for name in TABLES:
        op.execute(f'ALTER TABLE {source}."{name}" SET SCHEMA {target}')
    for name in ENUMS:
        op.execute(f'ALTER TYPE {source}."{name}" SET SCHEMA {target}')
    for signature in FUNCTIONS:
        op.execute(f"ALTER FUNCTION {source}.{signature} SET SCHEMA {target}")


def pin_functions(schema: str) -> None:
    """Mengunci resolusi tabel fungsi dan trigger agar tidak mengikuti search_path pemanggil."""
    for signature in FUNCTIONS:
        op.execute(
            f"ALTER FUNCTION {schema}.{signature} "
            f"SET search_path TO {schema}, pg_catalog, public, extensions"
        )


def upgrade() -> None:
    """Memindahkan instalasi legacy dan menyiapkan role layanan dengan hak schema terbatas."""
    op.execute("CREATE SCHEMA IF NOT EXISTS cortex")
    # Instalasi baru dibuat di Cortex oleh env; public dapat dimiliki aplikasi lain.
    if op.get_context().as_sql:
        raise RuntimeError("Migrasi namespace memerlukan inspeksi database online.")
    legacy = op.get_bind().exec_driver_sql(
        "SELECT to_regclass('cortex.papers') IS NULL"
    ).scalar()
    if legacy:
        move_objects("public", "cortex")
    pin_functions("cortex")
    for role in ROLES:
        op.execute(f"""
            DO $$ BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                    CREATE ROLE {role} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
                        NOINHERIT NOREPLICATION NOBYPASSRLS;
                ELSIF EXISTS (
                    SELECT 1 FROM pg_roles WHERE rolname='{role}' AND
                        (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole
                         OR rolreplication OR rolinherit)
                ) THEN
                    RAISE EXCEPTION 'Role Cortex memiliki hak yang tidak sesuai: {role}';
                END IF;
            END $$;
        """)
        op.execute(f"GRANT {role} TO CURRENT_USER")
        op.execute(f"GRANT USAGE ON SCHEMA cortex TO {role}")
        op.execute(f"GRANT SELECT ON cortex.alembic_version TO {role}")
        for name in TABLES:
            op.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON cortex."{name}" TO {role}')
    for name in TABLES:
        op.execute(f'ALTER TABLE cortex."{name}" ENABLE ROW LEVEL SECURITY')
        op.execute(
            f'CREATE POLICY cortex_service_access ON cortex."{name}" '
            'TO cortex_api, cortex_worker USING (true) WITH CHECK (true)'
        )
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='cortex_keda') THEN
                CREATE ROLE cortex_keda NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
                    NOINHERIT NOREPLICATION NOBYPASSRLS;
            ELSIF EXISTS (
                SELECT 1 FROM pg_roles WHERE rolname='cortex_keda' AND
                    (rolcanlogin OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole
                     OR rolreplication OR rolinherit)
            ) THEN
                RAISE EXCEPTION 'Role KEDA memiliki hak yang tidak sesuai';
            END IF;
        END $$;
        GRANT cortex_keda TO CURRENT_USER;
        GRANT USAGE ON SCHEMA cortex TO cortex_keda;
        GRANT SELECT ON cortex.job_queue TO cortex_keda;
        CREATE POLICY cortex_keda_read ON cortex.job_queue FOR SELECT TO cortex_keda USING (true);
    """)
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN
                GRANT USAGE ON SCHEMA cortex TO authenticated;
            END IF;
        END $$;
    """)
    op.execute("SET LOCAL search_path TO cortex, pg_catalog, public, extensions")


def downgrade() -> None:
    """Mengembalikan objek legacy jika public bebas benturan; histori tetap terisolasi di Cortex."""
    op.execute("DROP POLICY cortex_keda_read ON cortex.job_queue")
    for name in TABLES:
        op.execute(f'DROP POLICY cortex_service_access ON cortex."{name}"')
    move_objects("cortex", "public")
    pin_functions("public")
