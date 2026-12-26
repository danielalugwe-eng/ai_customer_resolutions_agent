import json
import os
from collections.abc import Iterator
from threading import BoundedSemaphore
from typing import Any
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from retail.app import create_app
from retail.seed import seed_additions, seed_catalogue
from retail.settings import ROOT, Settings
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError, OperationalError
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema

from qa.engineering.run_disposable_engineering_tests import DATABASE, PORT
from qa.milestone_1.conftest import Shopper


def guarded_test_url(raw: str, role: str) -> URL:
    try:
        url = make_url(raw)
    except (ArgumentError, ValueError):
        raise ValueError(
            "Disposable test connection configuration is invalid"
        ) from None
    if (
        url.drivername != "postgresql+psycopg"
        or url.host != "127.0.0.1"
        or url.port != PORT
        or url.database != DATABASE
        or url.username != role
        or bool(url.query)
    ):
        raise ValueError(
            "Engineering tests require the approved loopback test database, port and role"
        )
    return url


def engineering_test_urls() -> tuple[URL, URL]:
    migration_raw = os.environ.get("TEST_MIGRATION_DATABASE_URL")
    runtime_raw = os.environ.get("TEST_DATABASE_URL")
    if not migration_raw or not runtime_raw:
        pytest.skip("Both explicit disposable database connection settings are required")
    migration_base = guarded_test_url(migration_raw, "m1_migrator")
    runtime_base = guarded_test_url(runtime_raw, "m1_runtime")
    if migration_base.port != runtime_base.port:
        raise ValueError(
            "Migration and runtime tests must use the same loopback test server"
        )

    return migration_base, runtime_base


@pytest.fixture(scope="session")
def engineering_environment() -> Iterator[dict[str, Any]]:
    migration_base, runtime_base = engineering_test_urls()
    slots = BoundedSemaphore(12)

    def bounded_engine(url: URL):
        engine = create_engine(
            url,
            poolclass=NullPool,
            hide_parameters=True,
            connect_args={"connect_timeout": 5, "hostaddr": "127.0.0.1"},
        )

        @event.listens_for(engine, "do_connect")
        def connect(dialect, connection_record, args, kwargs):
            if not slots.acquire(timeout=5):
                raise RuntimeError("Disposable test connection limit reached")
            try:
                connection = dialect.loaded_dbapi.connect(*args, **kwargs)
            except BaseException:
                slots.release()
                raise
            connection_record.info["engineering_slot"] = True
            return connection

        @event.listens_for(engine, "close")
        def close(connection, connection_record):
            if connection_record.info.pop("engineering_slot", False):
                slots.release()

        return engine

    migration_engine = bounded_engine(migration_base)
    runtime_engine = bounded_engine(runtime_base)
    schema = "qa_engineering_" + uuid4().hex
    created = False
    try:
        try:
            for engine, role in (
                (migration_engine, "m1_migrator"),
                (runtime_engine, "m1_runtime"),
            ):
                with engine.connect() as connection:
                    assert connection.execute(
                        text("SELECT current_database(), current_user")
                    ).one() == (DATABASE, role)
        except OperationalError:
            pytest.skip(
                "Approved loopback test database is unavailable; no schema was created"
            )

        with migration_engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        created = True
        migration_engine.dispose()
        runtime_engine.dispose()
        scoped_options = {
            "options": "-csearch_path=" + schema,
            "hostaddr": "127.0.0.1",
            "connect_timeout": "5",
        }
        migration_url = migration_base.update_query_dict(scoped_options)
        runtime_url = runtime_base.update_query_dict(scoped_options)
        migration_engine = bounded_engine(migration_url)
        runtime_engine = bounded_engine(runtime_url)
        with migration_engine.connect() as connection:
            assert connection.execute(
                text("SELECT current_database(), current_schema()")
            ).one() == (DATABASE, schema)

        settings = Settings(
            _env_file=None,
            database_url=SecretStr(runtime_url.render_as_string(hide_password=False)),
            migration_database_url=SecretStr(
                migration_url.render_as_string(hide_password=False)
            ),
            app_secret=SecretStr("engineering-synthetic-" + uuid4().hex),
            environment="test",
            cookie_secure=False,
            allowed_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
            simulation_mode="manual",
            support_model_mode="deterministic",
            openai_api_key=None,
        )
        # Migration configuration is injected; no application .env or provider key is loaded.
        with pytest.MonkeyPatch.context() as configuration:
            configuration.setattr("retail.settings.get_settings", lambda: settings)
            command.upgrade(
                Config(str(ROOT / "backend/alembic.ini")), "head"
            )
        counts = seed_catalogue(migration_engine)
        additions = seed_additions(migration_engine)
        for engine in (migration_engine, runtime_engine):
            with engine.connect() as connection:
                assert connection.execute(
                    text("SELECT current_database(), current_schema()")
                ).one() == (DATABASE, schema)
        yield {
            "app": create_app(settings, runtime_engine),
            "migration_engine": migration_engine,
            "runtime_engine": runtime_engine,
            "schema": schema,
            "seed_counts": counts,
            "additions_counts": additions,
        }
    finally:
        runtime_engine.dispose()
        migration_engine.dispose()
        if created:
            print(
                json.dumps(
                    {
                        "created_test_schema": schema,
                        "database": DATABASE,
                        "cleanup": "retained; no DROP or TRUNCATE",
                    }
                )
            )


@pytest.fixture
def engineering_shopper(engineering_environment):
    shopper = Shopper(engineering_environment["app"])
    shopper.register()
    try:
        yield shopper
    finally:
        shopper.close()
