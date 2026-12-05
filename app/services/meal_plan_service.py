"""Weekly meal plans: read a student's own plan and submit it once. Owner: Dev A.

Rules (docs/ARCHITECTURE.md §5.1, database/schema.sql §2):
  * A plan is submitted once, in ONE transaction: insert header (pending) -> insert items ->
    mark submitted. Any error rolls everything back, so a half-written plan never exists.
  * After that the plan is locked. The database triggers reject any edit, resubmission or
    delete; this service never tries to work around them, it only translates their messages.
  * Only submitted plans are ever returned.
"""
import sqlite3
from datetime import date, datetime
from zoneinfo import ZoneInfo

from ..db import get_db

IST = ZoneInfo("Asia/Kolkata")
MEAL_TYPES = ("breakfast", "lunch", "dinner")

# Trigger / constraint message (start of text) -> (API error code, HTTP status).
# See TEAM_GUIDE.md §7 for this mapping.
DB_ERRORS = {
    "plan_already_submitted": ("plan_already_submitted", 409),
    "UNIQUE constraint failed: meal_plans": ("plan_already_submitted", 409),
    "plan_locked": ("plan_already_submitted", 409),
    "week_already_started": ("week_already_started", 422),
    "not_a_monday": ("not_a_monday", 400),
    "meal_date_outside_plan_week": ("validation_error", 400),
    "plan_empty": ("validation_error", 400),
    "UNIQUE constraint failed: meal_plan_items": ("validation_error", 400),
}


class MealPlanError(Exception):
    """A plan could not be saved. `code` and `status` are ready for errors.api_error()."""

    def __init__(self, code: str, status: int, message: str):
        super().__init__(message)
        self.code = code
        self.status = status
        self.message = message


def today_ist() -> date:
    """Today's date in Asia/Kolkata (never the server's own time zone)."""
    return datetime.now(IST).date()


def get_plan(student_id: int, week_start: str) -> dict:
    """The student's submitted plan for a week, in the API.md GET shape."""
    db = get_db()
    plan = db.execute(
        "SELECT id, submitted_at FROM meal_plans "
        "WHERE student_id = ? AND week_start = ? AND status = 'submitted'",
        (student_id, week_start),
    ).fetchone()

    if plan is None:
        return {
            "week_start": week_start,
            "submitted": False,
            "can_submit": week_start > today_ist().isoformat(),
            "submitted_at": None,
            "items": [],
        }

    rows = db.execute(
        "SELECT meal_date, meal_type, will_attend FROM meal_plan_items WHERE meal_plan_id = ? "
        "ORDER BY meal_date, CASE meal_type WHEN 'breakfast' THEN 1 WHEN 'lunch' THEN 2 ELSE 3 END",
        (plan["id"],),
    ).fetchall()
    return {
        "week_start": week_start,
        "submitted": True,
        "can_submit": False,
        "submitted_at": plan["submitted_at"],
        "items": [
            {"meal_date": r["meal_date"], "meal_type": r["meal_type"], "will_attend": bool(r["will_attend"])}
            for r in rows
        ],
    }


def submit_plan(student_id: int, week_start: str, items: list) -> dict:
    """Save and lock a plan in one transaction. `items` are already validated dicts with
    meal_date, meal_type and will_attend (bool). Returns the plan in the GET shape."""
    db = get_db()
    try:
        # IMMEDIATE takes the write lock now, so two submissions can't interleave.
        db.execute("BEGIN IMMEDIATE")
        cur = db.execute(
            "INSERT INTO meal_plans (student_id, week_start) VALUES (?, ?)",
            (student_id, week_start),
        )
        plan_id = cur.lastrowid
        for item in items:
            db.execute(
                "INSERT INTO meal_plan_items (meal_plan_id, meal_date, meal_type, will_attend) "
                "VALUES (?, ?, ?, ?)",
                (plan_id, item["meal_date"], item["meal_type"], int(item["will_attend"])),
            )
        db.execute(
            "UPDATE meal_plans SET status = 'submitted', "
            "submitted_at = datetime('now', '+5 hours', '+30 minutes') WHERE id = ?",
            (plan_id,),
        )
        db.commit()
    except sqlite3.DatabaseError as exc:
        db.rollback()
        raise _translate(exc)
    return get_plan(student_id, week_start)


def _translate(exc: sqlite3.DatabaseError):
    """Turn a trigger/constraint error into a MealPlanError; anything else is re-raised as is."""
    text = str(exc)
    for prefix, (code, status) in DB_ERRORS.items():
        if text.startswith(prefix):
            return MealPlanError(code, status, _MESSAGES[code])
    return exc


_MESSAGES = {
    "plan_already_submitted": "You have already submitted a plan for this week.",
    "week_already_started": "This week has already started. You can only plan upcoming weeks.",
    "not_a_monday": "week_start must be a Monday in YYYY-MM-DD format.",
    "validation_error": "The meal choices are not valid for this week.",
}
