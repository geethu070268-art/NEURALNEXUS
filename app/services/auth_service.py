"""Accounts: student registration, password checks and loading the logged-in user. Owner: Dev A.

All SQL for authentication lives here (blueprints never run SQL). Passwords are stored only
as werkzeug hashes, never in plain text.
"""
import sqlite3

from werkzeug.security import check_password_hash, generate_password_hash

from ..db import get_db
from . import qr_service


class DuplicateAccountError(Exception):
    """Raised when the USN or email is already registered. `field` is "usn" or "email"."""

    def __init__(self, field: str):
        super().__init__(field)
        self.field = field


def register_student(usn, full_name, email, password, department=None, hostel=None) -> dict:
    """Create a student and their first QR token in ONE transaction. Returns id, usn, full_name."""
    db = get_db()
    try:
        with db:  # commits if everything succeeds, rolls back if anything fails
            cur = db.execute(
                "INSERT INTO students (usn, full_name, email, password_hash, department, hostel) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (usn, full_name, email, generate_password_hash(password), department, hostel),
            )
            student_id = cur.lastrowid
            qr_service.issue_token(student_id)
    except sqlite3.IntegrityError as exc:
        # Let the database's UNIQUE constraints decide, instead of check-then-insert.
        if "students.usn" in str(exc):
            raise DuplicateAccountError("usn")
        if "students.email" in str(exc):
            raise DuplicateAccountError("email")
        raise
    return {"id": student_id, "usn": usn, "full_name": full_name}


def find_account(role: str, identifier: str):
    """Look up a student by USN (role "student") or a staff user by username (role "staff")."""
    db = get_db()
    if role == "student":
        return db.execute(
            "SELECT id, full_name, password_hash, is_active FROM students WHERE usn = ?",
            (identifier,),
        ).fetchone()
    return db.execute(
        "SELECT id, full_name, password_hash, is_active, role AS staff_role "
        "FROM staff_users WHERE username = ?",
        (identifier,),
    ).fetchone()


def password_matches(account, password: str) -> bool:
    return check_password_hash(account["password_hash"], password)


def update_student_profile(student_id: int, fields: dict) -> dict:
    """Update validated profile fields, keeping SQL and password hashing in this service."""
    allowed = {"full_name", "department", "hostel", "password"}
    if not fields or not fields.keys() <= allowed:
        raise ValueError("Profile update fields are invalid.")

    assignments, values = [], []
    for field in ("full_name", "department", "hostel", "password"):
        if field not in fields:
            continue
        value = fields[field]
        if field == "password":
            field, value = "password_hash", generate_password_hash(value)
        assignments.append(f"{field} = ?")
        values.append(value)
    values.append(student_id)

    db = get_db()
    db.execute(f"UPDATE students SET {', '.join(assignments)} WHERE id = ?", values)
    row = db.execute(
        "SELECT usn, full_name, email, department, hostel FROM students WHERE id = ?",
        (student_id,),
    ).fetchone()
    db.commit()
    return dict(row)


def load_user(user_id: int, role: str):
    """Fetch the logged-in user for a session. Returns a row with id, full_name, is_active
    (and staff_role for staff), or None if the account no longer exists."""
    db = get_db()
    if role == "student":
        return db.execute(
            "SELECT id, full_name, is_active FROM students WHERE id = ?", (user_id,)
        ).fetchone()
    if role == "staff":
        return db.execute(
            "SELECT id, full_name, is_active, role AS staff_role FROM staff_users WHERE id = ?",
            (user_id,),
        ).fetchone()
    return None
