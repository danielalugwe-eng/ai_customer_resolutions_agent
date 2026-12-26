"""Independently fence the approved database endpoint without opening a connection."""

import socket
from pathlib import Path

import pytest
from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg

from qa.engineering import conftest as target
from qa.engineering.run_disposable_engineering_tests import DATABASE


def url(role: str, port: int | None) -> str:
    address = "127.0.0.1" if port is None else f"127.0.0.1:{port}"
    return f"postgresql+psycopg://{role}@{address}/{DATABASE}"


@pytest.fixture(autouse=True)
def no_external_resources(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail(
            "Pure target validation attempted a connection or private-file read"
        )

    monkeypatch.setattr(target, "create_engine", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    for name in ("exists", "is_file", "read_text", "read_bytes"):
        original = getattr(Path, name)

        def guarded_file(path, *args, _original=original, **kwargs):
            if ".local" in path.parts or path.name.startswith(".env") or path.suffix == ".env":
                pytest.fail("Pure target validation attempted a private-file probe")
            return _original(path, *args, **kwargs)

        monkeypatch.setattr(Path, name, guarded_file)


@pytest.mark.parametrize("role", ["m1_migrator", "m1_runtime"])
def test_approved_target_matches_effective_psycopg_arguments(role):
    checked = target.guarded_test_url(url(role, 55433), role)
    _, actual = PGDialect_psycopg().create_connect_args(checked)
    assert (actual["host"], actual["port"], actual["dbname"], actual["user"]) == (
        "127.0.0.1",
        55433,
        DATABASE,
        role,
    )


@pytest.mark.parametrize("role", ["m1_migrator", "m1_runtime"])
@pytest.mark.parametrize("port", [None, 5432, 55432, 0])
def test_nonapproved_or_implicit_port_is_rejected_before_resources(role, port):
    with pytest.raises(ValueError):
        target.guarded_test_url(url(role, port), role)


@pytest.mark.parametrize("port", [55432, 55433])
def test_the_development_servers_own_test_database_is_rejected(port):
    with pytest.raises(ValueError):
        target.guarded_test_url(
            f"postgresql+psycopg://m1_runtime@127.0.0.1:{port}/retail_m1_test", "m1_runtime"
        )


def configure_pair(monkeypatch, migration_port, runtime_port):
    monkeypatch.setenv(
        "TEST_MIGRATION_DATABASE_URL", url("m1_migrator", migration_port)
    )
    monkeypatch.setenv("TEST_DATABASE_URL", url("m1_runtime", runtime_port))


def test_explicit_approved_pair_does_not_read_private_fallback(monkeypatch):
    configure_pair(monkeypatch, 55433, 55433)
    checked = target.engineering_test_urls()
    assert len(checked) == 2
    assert all(
        item.port == 55433 and item.database == DATABASE for item in checked
    )


@pytest.mark.parametrize("missing", ["TEST_DATABASE_URL", "TEST_MIGRATION_DATABASE_URL", "both"])
def test_missing_explicit_connections_skip_before_any_private_file_probe(monkeypatch, missing):
    configure_pair(monkeypatch, 55433, 55433)
    for name in ("TEST_DATABASE_URL", "TEST_MIGRATION_DATABASE_URL"):
        if missing in {name, "both"}:
            monkeypatch.delenv(name)
    with pytest.raises(pytest.skip.Exception, match="Both explicit disposable database connection settings are required"):
        target.engineering_test_urls()


@pytest.mark.parametrize("port", [None, 5432, 55432])
def test_equal_ports_are_not_sufficient_to_authorize_a_different_server(
    monkeypatch, port
):
    configure_pair(monkeypatch, port, port)
    with pytest.raises(ValueError):
        target.engineering_test_urls()


@pytest.mark.parametrize("ports", [(55433, 5432), (55432, 55433)])
def test_mismatched_target_pair_stays_rejected(monkeypatch, ports):
    configure_pair(monkeypatch, *ports)
    with pytest.raises(ValueError):
        target.engineering_test_urls()


def test_malformed_port_error_does_not_echo_untrusted_configuration():
    marker = "fictional-private-port-canary"
    raw = url("m1_runtime", 55433).replace(":55433/", f":{marker}/")
    with pytest.raises(ValueError) as failure:
        target.guarded_test_url(raw, "m1_runtime")
    assert marker not in str(failure.value)
