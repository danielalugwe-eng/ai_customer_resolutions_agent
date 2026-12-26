from alembic import op

revision = "0002_quantity_and_audit"
down_revision = "0001_retail"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE cart_items DROP CONSTRAINT cart_items_quantity_check")
    op.execute("ALTER TABLE cart_items ADD CONSTRAINT positive_cart_quantity CHECK (quantity > 0)")
    op.execute("ALTER TABLE orders ALTER COLUMN total_minor TYPE BIGINT")
    op.execute("ALTER TABLE payments ALTER COLUMN amount_minor TYPE BIGINT")
    # ORM server-generated timestamps require SELECT for INSERT ... RETURNING.
    op.execute("GRANT SELECT ON audit_events TO m1_runtime")


def downgrade() -> None:
    raise RuntimeError(
        "Destructive downgrade is disabled; restore into a separate reviewed database"
    )
