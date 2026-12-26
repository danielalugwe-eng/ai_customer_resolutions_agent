from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.orm import Session

# SQLAlchemy opens at most 15 connections (5 + 10). Sign-in briefly needs a second one, so
# fewer requests than that may hold one at the same time.
REQUESTS_WITH_A_CONNECTION = 10


def make_engine(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


def set_merchant(db: Session, merchant_id: str) -> None:
    db.execute(
        text("SELECT set_config('retail.merchant_id', :merchant_id, true)"),
        {"merchant_id": merchant_id},
    )


def refuse_account_without_row_rules(connection: Connection) -> None:
    """Row rules keep the shops apart. PostgreSQL skips them for some accounts."""
    if connection.dialect.name == "postgresql" and connection.scalar(
        text(
            "SELECT rolsuper OR rolbypassrls OR COALESCE("
            "(SELECT pg_has_role(current_user, relowner, 'MEMBER') FROM pg_class"
            " WHERE oid = to_regclass('orders')), true)"
            " FROM pg_roles WHERE rolname = current_user"
        )
    ):
        raise RuntimeError(
            "The row rules do not bind the application's database account, or the tables are "
            "missing. Run the migrations and use the restricted runtime account."
        )
