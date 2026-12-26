from pathlib import Path

from alembic import op

revision = "0001_retail"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    sql = (Path(__file__).parent / "0001_retail.sql").read_text(encoding="utf-8")
    op.get_bind().exec_driver_sql(sql, execution_options={"no_parameters": True})


def downgrade() -> None:
    raise RuntimeError(
        "Destructive downgrade is disabled. Restore a reviewed backup into a separate database."
    )
