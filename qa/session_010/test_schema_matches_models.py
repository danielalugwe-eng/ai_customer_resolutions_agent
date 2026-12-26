"""The text lengths in the migrations must be those in the models. Static; no database is used."""

import re

import pytest
from retail.models import Base
from sqlalchemy import String

from qa.engineering.run_isolated_policy_tests import ROOT
from qa.session_005 import standin  # noqa: F401  (loads every model)

VERSIONS = ROOT / "backend/migrations/versions"


def migrated_lengths() -> dict[tuple[str, str], int]:
    lengths = {}
    for path in sorted([*VERSIONS.glob("0*.sql"), *VERSIONS.glob("0*.py")]):
        text = path.read_text(encoding="utf-8")
        for table, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\)", text, re.S):
            for column, size in re.findall(r"^\s*(\w+) VARCHAR\((\d+)\)", body, re.M):
                lengths[table, column] = int(size)
        for table, body in re.findall(r"ALTER TABLE (\w+)(.*?);", text, re.S):
            for column, size in re.findall(
                r"(?:ADD COLUMN|ALTER COLUMN) (\w+) (?:TYPE )?VARCHAR\((\d+)\)", body
            ):
                lengths[table, column] = int(size)
    return lengths


def test_every_text_column_has_the_length_the_model_expects():
    expected = {
        (table.name, column.name): column.type.length
        for table in Base.metadata.tables.values()
        for column in table.columns
        if type(column.type) is String and column.type.length
    }
    migrated = migrated_lengths()
    assert len(expected) > 40
    assert {key: migrated.get(key) for key in expected} == expected


def test_every_allowed_value_fits_its_column():
    too_long = []
    for table in Base.metadata.tables.values():
        for constraint in table.constraints:
            text = str(getattr(constraint, "sqltext", ""))
            for column, values in re.findall(r"(\w+) IN \(([^)]*)\)", text):
                size = table.columns[column].type.length
                too_long += [
                    f"{table.name}.{column}: {value}"
                    for value in re.findall(r"'([^']*)'", values)
                    if size and len(value) > size
                ]
    assert too_long == []


def test_the_newest_migration_is_forward_only():
    source = (VERSIONS / "0009_message_role_length.py").read_text(encoding="utf-8")
    namespace = {}
    exec(compile(source, "0009", "exec"), namespace)  # noqa: S102 -- the project's own file
    assert namespace["down_revision"] == "0008_escalation_reason"
    with pytest.raises(RuntimeError, match="forward"):
        namespace["downgrade"]()
