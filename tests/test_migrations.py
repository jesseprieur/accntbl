import os
import tempfile

import pytest
from flask_migrate import upgrade
from sqlalchemy import inspect

from app import create_app
from app.extensions import db


@pytest.fixture
def app():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    app = create_app("testing")
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{path}"
    yield app
    os.remove(path)


@pytest.fixture
def runner(app):
    return app.test_cli_runner()


def test_alembic_upgrade_head_creates_all_model_tables(app):
    with app.app_context():
        upgrade()

        inspector = inspect(db.engine)
        actual_tables = set(inspector.get_table_names())

    expected_tables = set(db.metadata.tables.keys()) | {"alembic_version"}
    assert expected_tables <= actual_tables


def test_db_downgrade_dash_one_without_separator_is_misparsed_as_an_option(app, runner):
    # Regression guard for the README's documented rollback command: a bare
    # "-1" revision arg is swallowed by Click as an option flag, not passed
    # through to Alembic as the target revision.
    runner.invoke(args=["db", "upgrade"])

    result = runner.invoke(args=["db", "downgrade", "-1"])

    assert result.exit_code != 0
    assert "No such option" in result.output


def test_db_downgrade_dash_one_with_separator_reverts_one_migration(app, runner):
    # This is the syntax README.md actually documents:
    # `flask db downgrade -- -1`
    runner.invoke(args=["db", "upgrade"])

    result = runner.invoke(args=["db", "downgrade", "--", "-1"])
    assert result.exit_code == 0

    with app.app_context():
        inspector = inspect(db.engine)
        actual_tables = set(inspector.get_table_names())
        columns = {col["name"] for col in inspector.get_columns("categories")}

    model_tables = set(db.metadata.tables.keys())
    # This test guards the `-- -1` CLI syntax itself: one step back reverts
    # only the latest migration (c4d8e1f6a9b0, which adds the
    # `balance_snapshots` table) — the `system_role` column added by the
    # migration before it, and every other base-migration table, survives.
    assert model_tables - {"balance_snapshots"} <= actual_tables
    assert "balance_snapshots" not in actual_tables
    assert "system_role" in columns


def test_db_downgrade_to_base_reverts_all_tables(app, runner):
    runner.invoke(args=["db", "upgrade"])

    result = runner.invoke(args=["db", "downgrade", "base"])
    assert result.exit_code == 0

    with app.app_context():
        inspector = inspect(db.engine)
        actual_tables = set(inspector.get_table_names())

    model_tables = set(db.metadata.tables.keys())
    assert not (model_tables & actual_tables)
