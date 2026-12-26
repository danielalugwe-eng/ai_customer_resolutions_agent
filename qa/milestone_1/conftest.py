import os
import subprocess
import sys
from itertools import count
from pathlib import Path
from uuid import uuid4

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
CLIENTS = count(1)


@pytest.fixture(scope="session")
def qa_environment():
    from retail.app import create_app
    from retail.seed import seed_catalogue
    from retail.settings import Settings

    private_env = Path(os.environ.get("M1_ENV_FILE", ROOT / ".local/m1.env"))
    values = dotenv_values(private_env)
    migration_base = make_url(values["TEST_MIGRATION_DATABASE_URL"])
    runtime_base = make_url(values["TEST_DATABASE_URL"])
    assert migration_base.database == runtime_base.database == "retail_m1_test"
    assert migration_base.host == runtime_base.host == "127.0.0.1"
    schema = "qa_m1_" + uuid4().hex
    admin = create_engine(migration_base, hide_parameters=True)
    with admin.begin() as db:
        db.execute(text(f"CREATE SCHEMA {schema}"))
        db.execute(text(f"GRANT USAGE ON SCHEMA {schema} TO m1_runtime"))
    migration_url = migration_base.update_query_dict({"options": f"-csearch_path={schema}"})
    runtime_url = runtime_base.update_query_dict({"options": f"-csearch_path={schema}"})
    env = dict(
        os.environ,
        MIGRATION_DATABASE_URL=migration_url.render_as_string(hide_password=False),
        M1_ENV_FILE=str(private_env),
    )
    try:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT / "backend",
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
        )
        assert result.returncode == 0, result.stderr.replace(
            migration_base.password or "", "[REDACTED]"
        )
        migration_engine = create_engine(migration_url, hide_parameters=True)
        runtime_engine = create_engine(runtime_url, hide_parameters=True)
        counts = seed_catalogue(migration_engine)
        settings = Settings(
            _env_file=str(private_env),
            database_url=SecretStr(runtime_url.render_as_string(hide_password=False)),
            migration_database_url=SecretStr(migration_url.render_as_string(hide_password=False)),
            environment="test",
            cookie_secure=False,
            allowed_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
            simulation_mode="manual",
        )
        app = create_app(settings, runtime_engine)
        yield {
            "app": app,
            "migration_engine": migration_engine,
            "runtime_engine": runtime_engine,
            "seed_counts": counts,
            "schema": schema,
            "settings": settings,
        }
        runtime_engine.dispose()
        migration_engine.dispose()
    finally:
        with admin.begin() as db:
            db.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()


class Shopper:
    def __init__(self, app, slug="juniper"):
        self.slug = slug
        self.base = f"/api/v1/merchants/{slug}"
        self.client = TestClient(
            app, base_url="http://127.0.0.1:8000", client=(f"192.0.2.{next(CLIENTS)}", 50000)
        )
        self.client.headers["Origin"] = "http://127.0.0.1:5173"
        response = self.client.get(self.base + "/auth/csrf")
        assert response.status_code == 200
        self.client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        self.email = f"qa-{uuid4().hex}@example.com"
        self.password = "Fictional-QA-passphrase-839!"
        self.user = None

    def register(self):
        response = self.client.post(
            self.base + "/auth/register",
            json={"email": self.email, "password": self.password, "display_name": "QA shopper"},
        )
        assert response.status_code in (200, 201), response.text
        self.user = response.json()["user"]
        self.client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        return response

    def put(self, variant_id, quantity=1):
        return self.client.put(self.base + f"/cart/items/{variant_id}", json={"quantity": quantity})

    def cart(self):
        response = self.client.get(self.base + "/cart")
        assert response.status_code == 200, response.text
        return response.json()

    def checkout(self, version, key, outcome="success"):
        return self.client.post(
            self.base + "/checkouts",
            json={"cart_version": version, "simulation_outcome": outcome},
            headers={"Idempotency-Key": key},
        )

    def close(self):
        self.client.close()


@pytest.fixture
def shopper(qa_environment):
    shopper = Shopper(qa_environment["app"])
    shopper.register()
    try:
        yield shopper
    finally:
        shopper.close()


@pytest.fixture
def merchant_variant():
    return "a7768b01-1692-5ee8-99f3-20834224c4c6"
