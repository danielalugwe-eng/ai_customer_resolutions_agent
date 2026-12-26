from pathlib import Path

from alembic import op

revision = "0005_support"
down_revision = "0004_transition_null_check"
branch_labels = None
depends_on = None


def upgrade() -> None:
    sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    op.get_bind().exec_driver_sql(sql)


def downgrade() -> None:
    raise RuntimeError("Support history destruction is disabled; use reviewed forward recovery")
