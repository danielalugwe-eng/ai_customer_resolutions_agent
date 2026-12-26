from alembic import op

revision = "0004_transition_null_check"
down_revision = "0003_runtime_permissions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE fulfilment_events DROP CONSTRAINT fulfilment_events_check")
    op.execute(
        "ALTER TABLE fulfilment_events ADD CONSTRAINT valid_fulfilment_transition CHECK ((from_state IS NULL AND to_state = 'placed') OR (from_state IS NOT NULL AND ((from_state = 'placed' AND to_state = 'processing') OR (from_state = 'processing' AND to_state = 'shipped') OR (from_state = 'shipped' AND to_state = 'delivered'))))"
    )


def downgrade() -> None:
    raise RuntimeError("State validation weakening is disabled; review a forward migration instead")
