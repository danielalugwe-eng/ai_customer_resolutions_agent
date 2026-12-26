from pathlib import Path

from alembic import op

# At most 32 characters: the size of the alembic_version.version_num column.
revision = "0008_escalation_reason"
down_revision = "0007_staff_case_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().exec_driver_sql(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade() -> None:
    raise RuntimeError(
        "Escalation history and permission changes are forward-only; use reviewed forward recovery"
    )
