from pathlib import Path

from alembic import op

# At most 32 characters: the size of the alembic_version.version_num column.
revision = "0010_manager_role"
down_revision = "0009_message_role_length"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade() -> None:
    raise RuntimeError("Manager roles are kept as records; use reviewed forward recovery")
