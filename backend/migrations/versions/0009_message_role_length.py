from alembic import op

revision = "0009_message_role_length"
down_revision = "0008_escalation_reason"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 'internal_note', allowed since 0007, has 13 characters and the column held 12.
    op.execute("ALTER TABLE support_messages ALTER COLUMN role TYPE VARCHAR(20);")


def downgrade() -> None:
    raise RuntimeError("Saved private notes would not fit; use reviewed forward recovery")
