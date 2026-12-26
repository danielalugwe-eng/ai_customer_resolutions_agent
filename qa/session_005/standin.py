"""A throwaway SQLite stand-in for PostgreSQL, so the real API can run without a database server.

The application code, the approved catalogue seed, sessions, CSRF checks, ownership
filters and the support workflow all run unchanged. What this does NOT exercise:
PostgreSQL row-level security, the migrations, PostgreSQL-only constraints and row
locking (SQLite ignores FOR UPDATE). Results from it are labelled as stand-in results.

Importing this module rewrites the ORM column types for SQLite, so a process that
uses it must not also talk to PostgreSQL.
"""

import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import SecretStr
from retail import support_models  # noqa: F401  (registers the support tables)
from retail.app import create_app
from retail.auth import PASSWORDS
from retail.cli import provision_operator, scoped_merchant
from retail.models import AuditEvent, Base, Order, User
from retail.orders import advance_order
from retail.seed import seed_catalogue
from retail.settings import Settings
from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Engine,
    String,
    TypeDecorator,
    create_engine,
    event,
    func,
    select,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session
from sqlalchemy.sql.schema import ColumnDefault


class UtcDateTime(TypeDecorator[datetime]):
    """Stores timezone-aware times as ISO text; SQLite has no timezone type."""

    impl = String
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Any) -> str | None:
        return None if value is None else value.astimezone(UTC).isoformat()

    def process_result_value(self, value: str | None, dialect: Any) -> datetime | None:
        return None if value is None else datetime.fromisoformat(value)


POSTGRESQL_ONLY = ("jsonb", "::", "~", "regexp")
# CHECK constraints SQLite cannot evaluate; every other CHECK constraint stays in force.
SKIPPED_CHECKS = sorted(
    f"{table.name}: {constraint.sqltext}"
    for table in Base.metadata.tables.values()
    for constraint in list(table.constraints)
    if isinstance(constraint, CheckConstraint)
    and any(token in str(constraint.sqltext) for token in POSTGRESQL_ONLY)
)
for table in Base.metadata.tables.values():
    table.constraints = {
        constraint
        for constraint in table.constraints
        if not isinstance(constraint, CheckConstraint)
        or not any(token in str(constraint.sqltext) for token in POSTGRESQL_ONLY)
    }

# SQLite accepts a text of any length. PostgreSQL refuses one that is too long, so this must too.
for table in Base.metadata.tables.values():
    for column in table.columns:
        if isinstance(column.type, String) and column.type.length:
            CheckConstraint(func.length(column) <= column.type.length, table=table)

for column in (column for table in Base.metadata.tables.values() for column in table.columns):
    if isinstance(column.type, JSONB):
        column.type = JSON(none_as_null=column.type.none_as_null)
    elif isinstance(column.type, DateTime):
        column.type = UtcDateTime()
    if column.server_default is not None and "now" in str(column.server_default.arg):
        # PostgreSQL's now() does not exist in SQLite; the client supplies the time instead.
        column.server_default = None
        ColumnDefault(lambda: datetime.now(UTC))._set_parent(column)  # type: ignore[attr-defined]


def standin_engine(path: Path) -> Engine:
    engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 30})

    @event.listens_for(engine, "connect")
    def connect(connection: Any, _: Any) -> None:
        # The app sets the PostgreSQL merchant context; SQLite only needs the call to succeed.
        connection.create_function("set_config", 3, lambda _name, value, _local: value)
        connection.execute("PRAGMA foreign_keys = ON")

    Base.metadata.create_all(engine)
    seed_catalogue(engine)
    return engine


def standin_settings(inspector: bool, origins: list[str]) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        # Required by Settings; never connected to, because the app receives the SQLite engine.
        database_url=SecretStr("postgresql+psycopg://unused@127.0.0.1:9/unused"),
        app_secret=SecretStr(secrets.token_urlsafe(48)),
        environment="test",
        cookie_secure=False,
        allowed_origins=origins,
        support_model_mode="deterministic",
        support_inspector=inspector,
    )


def standin_app(path: Path, inspector: bool, origins: list[str] | None = None) -> Any:
    engine = standin_engine(path)
    app = create_app(standin_settings(inspector, origins or ["http://127.0.0.1:5173"]), engine)
    return app, engine


def provision_staff(engine: Engine, slug: str, email: str, password: str) -> None:
    """Like `python -m retail.cli provision-staff`, but named so testers can tell accounts apart."""
    with Session(engine) as db, db.begin():
        merchant = scoped_merchant(db, slug)
        staff = User(
            merchant_id=merchant.id,
            email=email.strip().lower(),
            kind="staff",
            active=True,
            display_name=f"Simulation staff ({email.strip().lower().split('@')[0]})",
            password_hash=PASSWORDS.hash(password),
        )
        db.add(staff)
        db.flush()
        db.add(
            AuditEvent(
                merchant_id=merchant.id,
                actor_id=staff.id,
                event="simulation.staff_provisioned",
                target_ref=staff.id,
            )
        )


def move_order(engine: Engine, slug: str, reference: str, to_state: str, at: datetime) -> str:
    """Same transition as `python -m retail.cli simulate`, addressed by the receipt reference."""
    actor_id = provision_operator(engine, slug)
    with Session(engine) as db, db.begin():
        merchant = scoped_merchant(db, slug)
        order = db.scalar(
            select(Order).where(Order.merchant_id == merchant.id, Order.reference == reference)
        )
        actor = db.get(User, actor_id)
        if order is None or actor is None:
            raise ValueError("No order with that reference in this shop")
        key = f"standin-{order.id}-{to_state}"
        return advance_order(db, merchant, actor, order.id, to_state, key, at)
