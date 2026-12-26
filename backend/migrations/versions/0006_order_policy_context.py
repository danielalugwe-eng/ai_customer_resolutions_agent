from alembic import op
from sqlalchemy import Column
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006_order_policy_context"
down_revision = "0005_support"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # No default: old orders retain unknown applicability instead of being silently bound.
    op.add_column("orders", Column("policy_context", JSONB(none_as_null=True), nullable=True))
    op.create_check_constraint(
        "valid_order_policy_context",
        "orders",
        "policy_context IS NULL OR policy_context = "
        "jsonb_build_object('binding_state', 'UNBOUND_DEMO', "
        "'policy_bundle_id', NULL, 'policy_version', NULL, "
        "'policy_content_sha256', NULL, 'human_review_required', true)",
    )


def downgrade() -> None:
    raise RuntimeError(
        "Order policy history destruction is disabled; use reviewed forward recovery"
    )
