"""/api/auth — registration, login, logout, current user. Owner: Dev A. See docs/API.md §1.

Blueprints only parse input, call a service and shape JSON. SQL lives in services/auth_service.py.
"""
import re

from flask import Blueprint, request, session

from ...auth_utils import current_user, login_required
from ...errors import api_error
from ...services import auth_service

bp = Blueprint("auth", __name__)

USN_PATTERN = re.compile(r"^[A-Z0-9]{3}[0-9]{2}[A-Z]{2}[0-9]{3}$")  # e.g. 1BM26CS001
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")  # simple shape check only
MIN_PASSWORD_LENGTH = 8


def validation_error(message):
    return api_error("validation_error", message, 400)


def text_field(body, name):
    """Return body[name] as a stripped string, "" if missing, or None if it is not a string."""
    value = body.get(name, "")
    if value is None:
        return ""
    if not isinstance(value, str):
        return None
    return value.strip()


@bp.post("/student/register")
def register_student():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return validation_error("Send the registration details as a JSON object.")

    usn = text_field(body, "usn")
    full_name = text_field(body, "full_name")
    email = text_field(body, "email")
    department = text_field(body, "department")
    hostel = text_field(body, "hostel")
    password = body.get("password")

    if usn is None or not USN_PATTERN.match(usn.upper()):
        return validation_error("USN must follow the college format, e.g. 1BM26CS001.")
    if not full_name or len(full_name) > 100:
        return validation_error("Full name is required (at most 100 characters).")
    if not email or len(email) > 254 or not EMAIL_PATTERN.match(email):
        return validation_error("A valid college email address is required.")
    if not isinstance(password, str) or not (MIN_PASSWORD_LENGTH <= len(password) <= 128):
        return validation_error(f"Password must be {MIN_PASSWORD_LENGTH} to 128 characters.")
    if department is None or len(department) > 50:
        return validation_error("Department must be text (at most 50 characters).")
    if hostel is None or len(hostel) > 50:
        return validation_error("Hostel must be text (at most 50 characters).")

    try:
        student = auth_service.register_student(
            usn=usn.upper(),
            full_name=full_name,
            email=email.lower(),
            password=password,
            department=department or None,
            hostel=hostel or None,
        )
    except auth_service.DuplicateAccountError as exc:
        if exc.field == "usn":
            return api_error("usn_taken", "An account with this USN already exists.", 409)
        return api_error("email_taken", "An account with this email already exists.", 409)

    return student, 201


@bp.post("/login")
def login():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return validation_error("Send role, identifier and password as a JSON object.")

    role = body.get("role")
    identifier = text_field(body, "identifier")
    password = body.get("password")

    if role not in ("student", "staff"):
        return validation_error('role must be "student" or "staff".')
    if not identifier or not isinstance(password, str) or not password:
        return validation_error("identifier and password are required.")

    if role == "student":
        identifier = identifier.upper()  # USNs are stored in upper case

    account = auth_service.find_account(role, identifier)
    # Same answer for "no such user" and "wrong password", so nobody can probe for accounts.
    if account is None or not auth_service.password_matches(account, password):
        return api_error("invalid_credentials", "Wrong USN/username or password.", 401)
    if not account["is_active"]:
        return api_error("account_inactive", "This account has been deactivated.", 403)

    session.clear()  # start a fresh session for the new login
    session["user_id"] = account["id"]
    session["role"] = role
    return {"id": account["id"], "role": role, "name": account["full_name"]}


@bp.post("/logout")
def logout():
    session.clear()
    return {"logged_out": True}


@bp.get("/me")
@login_required()
def me():
    user = current_user()
    return {"id": user["id"], "role": session["role"], "name": user["full_name"]}
