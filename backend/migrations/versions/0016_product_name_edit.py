from pathlib import Path

from alembic import op

# At most 32 characters: the size of the alembic_version.version_num column.
revision = "0016_product_name_edit"
down_revision = "0015_price_edit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade() -> None:
    raise RuntimeError(
        "Name edits are audited; use reviewed forward recovery instead of a downgrade"
    )
