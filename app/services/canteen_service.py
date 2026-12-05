"""Database operations for the Dev B canteen slice. See docs/API.md §3."""
import sqlite3
from datetime import date, timedelta

from ..db import get_db
from .meal_plan_service import get_plan
from werkzeug.security import generate_password_hash


class AlreadyCollectedError(Exception):
    """The student already has an active collection for this meal and date."""

    def __init__(self, collected_at):
        super().__init__("already_collected")
        self.collected_at = collected_at


def create_staff(username: str, full_name: str, password: str, role: str = "staff") -> int:
    """Create a local staff login. The caller prompts for the password privately."""
    username = username.strip()
    full_name = full_name.strip()
    if not username or not full_name or not password:
        raise ValueError("Username, full name and password are required.")
    if role not in ("staff", "manager"):
        raise ValueError("Role must be staff or manager.")

    db = get_db()
    try:
        cursor = db.execute(
            "INSERT INTO staff_users (username, full_name, password_hash, role) VALUES (?, ?, ?, ?)",
            (username, full_name, generate_password_hash(password), role),
        )
        db.commit()
    except sqlite3.IntegrityError as exc:
        db.rollback()
        raise ValueError(f"A staff account named '{username}' already exists.") from exc
    return cursor.lastrowid


def record_collection(student, meal_date: str, meal_type: str, scanned_by: int) -> dict:
    """Record one scan. The database's partial unique index arbitrates duplicate scans."""
    day = date.fromisoformat(meal_date)
    week_start = (day - timedelta(days=day.weekday())).isoformat()
    plan = get_plan(student["id"], week_start)
    had_planned = plan["submitted"] and any(
        item["meal_date"] == meal_date
        and item["meal_type"] == meal_type
        and item["will_attend"]
        for item in plan["items"]
    )

    db = get_db()
    try:
        with db:
            cursor = db.execute(
                "INSERT INTO meal_collections "
                "(student_id, meal_date, meal_type, qr_token_id, scanned_by) "
                "VALUES (?, ?, ?, ?, ?)",
                (student["id"], meal_date, meal_type, student["qr_token_id"], scanned_by),
            )
            collection_id = cursor.lastrowid
            row = db.execute(
                "SELECT collected_at FROM meal_collections WHERE id = ?", (collection_id,)
            ).fetchone()
    except sqlite3.IntegrityError:
        # Do not check then insert: concurrent requests are resolved by uq_collection_once.
        # After rollback, only translate the error if an active duplicate actually exists.
        existing = db.execute(
            "SELECT collected_at FROM meal_collections "
            "WHERE student_id = ? AND meal_date = ? AND meal_type = ? AND voided_at IS NULL",
            (student["id"], meal_date, meal_type),
        ).fetchone()
        if existing is not None:
            raise AlreadyCollectedError(existing["collected_at"])
        raise

    return {"id": collection_id, "collected_at": row["collected_at"], "had_planned": bool(had_planned)}


def list_collections(meal_date: str, meal_type: str) -> list[dict]:
    """Active collections for one meal session, oldest scan first."""
    rows = get_db().execute(
        """
        SELECT c.id, c.meal_date, c.meal_type, c.collected_at, s.usn, s.full_name
          FROM meal_collections c
          JOIN students s ON s.id = c.student_id
         WHERE c.meal_date = ? AND c.meal_type = ? AND c.voided_at IS NULL
         ORDER BY c.collected_at, c.id
        """,
        (meal_date, meal_type),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "student": {"usn": row["usn"], "full_name": row["full_name"]},
            "meal_date": row["meal_date"],
            "meal_type": row["meal_type"],
            "collected_at": row["collected_at"],
        }
        for row in rows
    ]


def daily_counts(meal_date: str) -> dict[str, dict[str, int | None]]:
    """Collection and preparation totals for every meal on a date."""
    db = get_db()
    counts = {
        meal_type: {"collected": 0, "prepared": None}
        for meal_type in ("breakfast", "lunch", "dinner")
    }
    for row in db.execute(
        "SELECT meal_type, COUNT(*) AS total FROM meal_collections "
        "WHERE meal_date = ? AND voided_at IS NULL GROUP BY meal_type",
        (meal_date,),
    ):
        counts[row["meal_type"]]["collected"] = row["total"]
    for row in db.execute(
        "SELECT meal_type, servings_prepared FROM meal_preparations WHERE meal_date = ?",
        (meal_date,),
    ):
        counts[row["meal_type"]]["prepared"] = row["servings_prepared"]
    return counts


def void_collection(collection_id: int, voided_by: int) -> dict | None:
    """Soft-void one collection; repeating the same request is harmless."""
    db = get_db()
    with db:
        db.execute(
            "UPDATE meal_collections "
            "SET voided_at = datetime('now', '+5 hours', '+30 minutes'), voided_by = ? "
            "WHERE id = ? AND voided_at IS NULL",
            (voided_by, collection_id),
        )
        row = db.execute(
            "SELECT id, voided_at FROM meal_collections WHERE id = ?", (collection_id,)
        ).fetchone()
    return dict(row) if row is not None else None


def list_preparations(date_from: str | None = None, date_to: str | None = None) -> list[dict]:
    """Preparation records in an inclusive optional date range."""
    rows = get_db().execute(
        """
        SELECT meal_date, meal_type, servings_prepared, servings_leftover, menu_notes, updated_at
          FROM meal_preparations
         WHERE (? IS NULL OR meal_date >= ?) AND (? IS NULL OR meal_date <= ?)
         ORDER BY meal_date,
                  CASE meal_type WHEN 'breakfast' THEN 1 WHEN 'lunch' THEN 2 ELSE 3 END
        """,
        (date_from, date_from, date_to, date_to),
    ).fetchall()
    return [dict(row) for row in rows]


def get_preparation(meal_date: str, meal_type: str) -> dict | None:
    """Return an existing preparation row for a meal, if one has been recorded."""
    row = get_db().execute(
        "SELECT meal_date, meal_type, servings_prepared, servings_leftover, menu_notes, updated_at "
        "FROM meal_preparations WHERE meal_date = ? AND meal_type = ?",
        (meal_date, meal_type),
    ).fetchone()
    return dict(row) if row is not None else None


def upsert_preparation(meal_date: str, meal_type: str, servings_prepared: int,
                       servings_leftover: int | None, menu_notes: str | None,
                       recorded_by: int) -> dict:
    """Insert or replace the preparation data for one meal; all writes stay in this service."""
    db = get_db()
    with db:
        db.execute(
            """
            INSERT INTO meal_preparations
                (meal_date, meal_type, servings_prepared, servings_leftover, menu_notes, recorded_by)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT (meal_date, meal_type) DO UPDATE SET
                servings_prepared = excluded.servings_prepared,
                servings_leftover = excluded.servings_leftover,
                menu_notes = excluded.menu_notes,
                recorded_by = excluded.recorded_by,
                updated_at = datetime('now', '+5 hours', '+30 minutes')
            """,
            (meal_date, meal_type, servings_prepared, servings_leftover, menu_notes, recorded_by),
        )
        row = db.execute(
            "SELECT meal_date, meal_type, servings_prepared, servings_leftover, menu_notes, updated_at "
            "FROM meal_preparations WHERE meal_date = ? AND meal_type = ?",
            (meal_date, meal_type),
        ).fetchone()
    return dict(row)
