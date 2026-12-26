from alembic import context
from sqlalchemy import create_engine, pool

from retail.models import Base
from retail.settings import get_settings

settings = get_settings()
if settings.migration_database_url is None:
    raise ValueError("MIGRATION_DATABASE_URL is required for schema changes")


def run_migrations() -> None:
    engine = create_engine(
        settings.migration_database_url.get_secret_value(),
        poolclass=pool.NullPool,
        hide_parameters=True,
    )
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations()
