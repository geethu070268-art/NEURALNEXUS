"""SQLite access layer. Owned by Dev C. All other modules get a connection via get_db().

How it works:
  * get_db() opens ONE connection per request (or CLI command) and stores it on flask.g.
  * Every new connection turns on foreign keys (SQLite leaves them OFF by default).
  * close_db() runs automatically when the request ends.
  * init_db() creates the tables from database/schema.sql, but ONLY on an empty database,
    because schema.sql starts with DROP TABLE statements that would erase existing data.
"""
import sqlite3
from pathlib import Path

import click
from flask import current_app, g
from flask.cli import with_appcontext

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "database" / "schema.sql"


class DatabaseNotEmptyError(Exception):
    """Raised by init_db() when the database already contains tables, views or triggers."""


def get_db() -> sqlite3.Connection:
    """Return this request's database connection, opening it on first use."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"], detect_types=sqlite3.PARSE_DECLTYPES)
        g.db.row_factory = sqlite3.Row  # rows behave like dicts: row["usn"]
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None) -> None:
    """Close the connection at the end of the request, if one was opened."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def existing_schema_objects(db: sqlite3.Connection) -> list[str]:
    """Names of the tables, views, indexes and triggers already in the database."""
    rows = db.execute(
        "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    return [row["name"] for row in rows]


def init_db() -> None:
    """Create every table, view and trigger from database/schema.sql.

    Safe by design: refuses to run if the database already has any schema objects, so it can
    never wipe existing records. The whole script runs in one transaction, so a failure part-way
    leaves the database empty rather than half-built.
    """
    db = get_db()

    existing = existing_schema_objects(db)
    if existing:
        raise DatabaseNotEmptyError(
            f"database already contains {len(existing)} schema objects "
            f"(e.g. {', '.join(existing[:3])})"
        )

    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    try:
        db.executescript("BEGIN;\n" + schema_sql + "\nCOMMIT;")
    except sqlite3.Error:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


@click.command("init-db")
@with_appcontext
def init_db_command():
    """Create all tables from database/schema.sql (only if the database is empty)."""
    path = current_app.config["DATABASE"]
    try:
        init_db()
    except DatabaseNotEmptyError as exc:
        raise click.ClickException(
            f"Not initialised: {exc}.\n"
            f"Nothing was changed. To start over, delete {path} yourself and run init-db again."
        )
    click.echo(f"Initialised the database at {path}")


@click.command("create-staff")
@click.argument("username")
def create_staff_command(username):
    """Create a canteen staff account (prompts for password)."""
    raise NotImplementedError  # TODO(Dev B)


def init_app(app) -> None:
    """Hook db.py into the app: close connections after each request, add CLI commands."""
    app.teardown_appcontext(close_db)
    app.cli.add_command(init_db_command)
    app.cli.add_command(create_staff_command)
