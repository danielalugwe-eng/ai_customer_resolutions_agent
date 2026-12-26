from pathlib import Path

from alembic import op

# At most 32 characters: the size of the alembic_version.version_num column.
revision = "0013_item_cancellation"
down_revision = "0012_customer_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade() -> None:
    raise RuntimeError("Cancelled items and their notices would be lost; use reviewed forward recovery")
