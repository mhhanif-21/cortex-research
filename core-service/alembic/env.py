"""Menjalankan migrasi Cortex dengan histori terisolasi dan adopsi legacy terverifikasi."""

import os
from logging.config import fileConfig

from alembic import context
from alembic.script import ScriptDirectory
from sqlalchemy import engine_from_config, pool

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = None


def prepare_namespace(connection) -> bool:
    """Mengadopsi histori Cortex legacy dan mengembalikan apakah objek masih di public."""
    connection.exec_driver_sql("SELECT pg_advisory_xact_lock(706061419)")
    connection.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS cortex")
    legacy = connection.exec_driver_sql(
        "SELECT to_regclass('public.alembic_version') IS NOT NULL"
    ).scalar()
    legacy_layout = False
    if legacy:
        heads = connection.exec_driver_sql(
            "SELECT version_num FROM public.alembic_version"
        ).scalars().all()
        revisions = {item.revision for item in ScriptDirectory.from_config(config).walk_revisions()}
        known_cortex_history = any(head in revisions for head in heads)
        if known_cortex_history:
            markers = connection.exec_driver_sql(
                "SELECT to_regclass('public.papers') IS NOT NULL "
                "AND to_regclass('public.memberships') IS NOT NULL "
                "AND to_regclass('public.job_queue') IS NOT NULL"
            ).scalar()
            existing = connection.exec_driver_sql(
                "SELECT to_regclass('cortex.alembic_version') IS NOT NULL"
            ).scalar()
            if len(heads) != 1 or not markers or existing:
                raise RuntimeError("Histori Cortex ambigu; periksa namespace sebelum migrasi.")
            connection.exec_driver_sql("ALTER TABLE public.alembic_version SET SCHEMA cortex")
            legacy_layout = True
    search_path = (
        "public, cortex, pg_catalog, extensions"
        if legacy_layout else "cortex, pg_catalog, public, extensions"
    )
    connection.exec_driver_sql(
        f"SET LOCAL search_path TO {search_path}"
    )
    return legacy_layout


def run_migrations_offline() -> None:
    """Menghasilkan SQL migrasi tanpa inspeksi instalasi legacy."""
    url = os.environ.get("DATABASE_URL", config.get_main_option("sqlalchemy.url"))
    context.configure(
        url=url, target_metadata=target_metadata, literal_binds=True,
        dialect_opts={"paramstyle": "named"}, version_table_schema="cortex",
    )
    with context.begin_transaction():
        context.execute("CREATE SCHEMA IF NOT EXISTS cortex")
        context.execute("SET LOCAL search_path TO cortex, pg_catalog, public, extensions")
        context.run_migrations()


def run_migrations_online() -> None:
    """Memigrasikan struktur dan histori dalam satu transaksi dengan kunci eksklusif."""
    configuration = config.get_section(config.config_ini_section, {})
    url = os.environ.get("DATABASE_URL")
    if url:
        url = url.replace("postgresql://", "postgresql+psycopg2://", 1)
        url = url.replace("postgres://", "postgresql+psycopg2://", 1)
        configuration["sqlalchemy.url"] = url
    connectable = engine_from_config(configuration, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.begin() as connection:
        prepare_namespace(connection)
        context.configure(
            connection=connection, target_metadata=target_metadata,
            version_table_schema="cortex",
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
