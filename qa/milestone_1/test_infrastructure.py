from conftest import ROOT
from dotenv import dotenv_values
from sqlalchemy.engine import make_url


def test_api_runtime_configuration_excludes_administrative_credentials():
    from retail.settings import Settings

    path = ROOT / ".local/m1-runtime.env"
    values = dotenv_values(path)
    assert "DATABASE_URL" in values
    assert not {
        "MIGRATION_DATABASE_URL",
        "TEST_DATABASE_URL",
        "TEST_MIGRATION_DATABASE_URL",
    }.intersection(values)
    assert make_url(values["DATABASE_URL"]).username == "m1_runtime"
    settings = Settings(_env_file=path)
    assert settings.migration_database_url is None
    assert make_url(settings.database_url.get_secret_value()).username == "m1_runtime"
    script = (ROOT / "scripts/m1/run-local.ps1").read_text(encoding="utf-8")
    assert ".local/m1-runtime.env" in script
