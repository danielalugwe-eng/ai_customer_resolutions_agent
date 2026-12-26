from alembic import op

revision = "0003_runtime_permissions"
down_revision = "0002_quantity_and_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "REVOKE UPDATE ON users, sessions, carts, cart_items, orders, auth_limits FROM m1_runtime"
    )
    op.execute("GRANT UPDATE (email, display_name, password_hash, active) ON users TO m1_runtime")
    op.execute("GRANT UPDATE (csrf_hash, revoked_at) ON sessions TO m1_runtime")
    op.execute("GRANT UPDATE (version) ON carts TO m1_runtime")
    op.execute("GRANT UPDATE (quantity, reviewed_price_minor) ON cart_items TO m1_runtime")
    op.execute("GRANT UPDATE (status, next_transition_at) ON orders TO m1_runtime")
    op.execute("GRANT UPDATE (attempts) ON auth_limits TO m1_runtime")
    op.execute(
        "CREATE POLICY runtime_account_creation ON users AS RESTRICTIVE FOR INSERT TO m1_runtime WITH CHECK (kind IN ('customer','demo'))"
    )


def downgrade() -> None:
    raise RuntimeError("Permission weakening is disabled; review a forward migration instead")
