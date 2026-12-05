"""Tests for app/db.py: connections, foreign keys and the safe init-db command. Owner: Dev C."""
import os

from app import create_app
from app.db import DatabaseNotEmptyError, get_db, init_db

EXPECTED_TABLES = {
    "dataset_info", "students", "staff_users", "meal_plans", "meal_plan_items",
    "qr_tokens", "meal_collections", "meal_preparations", "forecasts",
}


def names(db, kind):
    rows = db.execute("SELECT name FROM sqlite_master WHERE type = ?", (kind,)).fetchall()
    return {row["name"] for row in rows}


def test_default_database_path_is_absolute_and_in_instance_folder():
    app = create_app()
    path = app.config["DATABASE"]
    assert os.path.isabs(path)
    assert path.endswith(os.path.join("instance", "neuralnexus.db"))


def test_same_connection_within_one_app_context(app):
    with app.app_context():
        assert get_db() is get_db()


def test_foreign_keys_are_on(app):
    with app.app_context():
        assert get_db().execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_foreign_keys_are_on_for_every_new_connection(app):
    for _ in range(2):
        with app.app_context():  # each context opens a brand-new connection
            assert get_db().execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_init_db_creates_schema(app):
    with app.app_context():
        db = get_db()
        assert EXPECTED_TABLES <= names(db, "table")
        assert {"v_submitted_plan_items", "v_meal_outcomes", "v_daily_collection_counts"} <= names(db, "view")
        assert "trg_meal_plans_no_delete" in names(db, "trigger")
        assert "trg_forecasts_update" in names(db, "trigger")
        row = db.execute("SELECT dataset_kind FROM dataset_info WHERE id = 1").fetchone()
        assert row["dataset_kind"] == "real"


def test_init_db_refuses_existing_database_and_keeps_data(app):
    with app.app_context():
        db = get_db()
        db.execute("UPDATE dataset_info SET dataset_kind = 'demo' WHERE id = 1")
        db.commit()

        try:
            init_db()
            assert False, "init_db should have refused"
        except DatabaseNotEmptyError:
            pass

        row = db.execute("SELECT dataset_kind FROM dataset_info WHERE id = 1").fetchone()
        assert row["dataset_kind"] == "demo"  # untouched


def test_init_db_cli_refuses_when_already_initialised(app, runner):
    result = runner.invoke(args=["init-db"])
    assert result.exit_code != 0
    assert "Not initialised" in result.output
    assert "Nothing was changed" in result.output


def test_init_db_cli_on_empty_database(tmp_path):
    app = create_app("app.config.TestConfig")
    app.config["DATABASE"] = str(tmp_path / "fresh.db")
    result = app.test_cli_runner().invoke(args=["init-db"])
    assert result.exit_code == 0, result.output
    assert "Initialised the database" in result.output
    with app.app_context():
        assert EXPECTED_TABLES <= names(get_db(), "table")
