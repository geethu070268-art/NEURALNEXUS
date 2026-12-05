"""Session helpers and role decorators shared by all blueprints. Owned by Dev A.

After login the session holds two values:
    session["user_id"]  id in students or staff_users
    session["role"]     "student" or "staff"   (a manager is a staff user with staff_role = "manager")

Usage in a blueprint:
    @bp.get("/profile")
    @login_required("student")
    def get_profile(): ...

Roles accepted by login_required:
    "student"  students only
    "staff"    staff users, including managers
    "manager"  staff users whose staff_users.role is "manager"
    None       anyone who is logged in
"""
from functools import wraps

from flask import g, session

from .errors import api_error
from .services import auth_service

ALLOWED_ROLES = (None, "student", "staff", "manager")


def current_user():
    """Load the logged-in user from the session into g.user and return it (or None)."""
    if "user" not in g:
        user_id = session.get("user_id")
        role = session.get("role")
        g.user = auth_service.load_user(user_id, role) if user_id else None
    return g.user


def login_required(role=None):
    """Decorator: 401 if not logged in, 403 if logged in with the wrong role or inactive."""
    if role not in ALLOWED_ROLES:
        raise ValueError(f"unknown role {role!r}")

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if user is None:
                session.clear()  # e.g. the account was removed; drop the stale cookie
                return api_error("unauthorized", "Please log in.", 401)
            if not user["is_active"]:
                session.clear()
                return api_error("account_inactive", "This account has been deactivated.", 403)

            session_role = session["role"]
            if role == "student" and session_role != "student":
                return api_error("forbidden", "Students only.", 403)
            if role == "staff" and session_role != "staff":
                return api_error("forbidden", "Canteen staff only.", 403)
            if role == "manager" and not (
                session_role == "staff" and user["staff_role"] == "manager"
            ):
                return api_error("forbidden", "Managers only.", 403)

            return view(*args, **kwargs)
        return wrapped
    return decorator
