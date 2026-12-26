from pathlib import Path

from alembic import op

# At most 32 characters: the size of the alembic_version.version_num column.
revision = "0018_case_and_policy_desk"
down_revision = "0017_refund_item"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade() -> None:
    raise RuntimeError(
        "Shop rules and case records are kept; use reviewed forward recovery instead of a downgrade"
    )
