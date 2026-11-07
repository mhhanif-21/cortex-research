"""Memisahkan sesi pencarian contoh Studio dari sesi riset biasa secara additive."""

from alembic import op

revision = "c13studiosamples01"
down_revision = "c12formatstudio01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Mengikat sesi contoh pada room pemilik tanpa mengubah sesi riset existing."""
    op.execute("""
        ALTER TABLE cortex.custom_search_sessions
          ADD COLUMN purpose text NOT NULL DEFAULT 'research', ADD COLUMN studio_room_id uuid;
        ALTER TABLE cortex.custom_search_sessions ADD CONSTRAINT custom_search_purpose
          CHECK ((purpose='research' AND studio_room_id IS NULL) OR
                 (purpose='studio_example' AND studio_room_id IS NOT NULL));
        ALTER TABLE cortex.custom_search_sessions ADD CONSTRAINT custom_search_studio_owner
          FOREIGN KEY(tenant_id,user_id,studio_room_id)
          REFERENCES cortex.format_studio_rooms(tenant_id,user_id,id) ON DELETE CASCADE;
        CREATE INDEX idx_search_studio_room ON cortex.custom_search_sessions(tenant_id,user_id,studio_room_id)
          WHERE purpose='studio_example';
    """)


def downgrade() -> None:
    """Menghapus sesi contoh sebelum mengembalikan kontrak sesi riset lama."""
    op.execute("""
        DELETE FROM cortex.custom_search_sessions WHERE purpose='studio_example';
        ALTER TABLE cortex.custom_search_sessions DROP CONSTRAINT custom_search_studio_owner;
        ALTER TABLE cortex.custom_search_sessions DROP CONSTRAINT custom_search_purpose;
        DROP INDEX cortex.idx_search_studio_room;
        ALTER TABLE cortex.custom_search_sessions DROP COLUMN studio_room_id, DROP COLUMN purpose;
    """)
