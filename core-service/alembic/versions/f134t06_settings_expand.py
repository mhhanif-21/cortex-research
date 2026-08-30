"""Expand durable settings with the third Asia/Jakarta schedule."""
from alembic import op
revision = "f134t06"
down_revision = "c4f134t04"
branch_labels = None
depends_on = None
def upgrade():
    op.execute("ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS reminder_time time NOT NULL DEFAULT '10:00';")
    op.execute("ALTER TABLE topic_plans ADD COLUMN IF NOT EXISTS generation_config jsonb NOT NULL DEFAULT '{\"min_reports\": 1, \"max_reports\": 4}'::jsonb;")
def downgrade():
    pass
