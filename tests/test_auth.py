"""Tests for /api/auth and the login_required decorator. See docs/API.md §1."""
import pytest
from flask import Blueprint

from app.auth_utils import login_required
from app.db import get_db
from conftest import DEFAULT_PASSWORD

REGISTER = "/api/auth/student/register"
LOGIN = "/api/auth/login"


def registration(**overrides):
    body = {"usn": "1AB21CS042", "full_name": "Asha Rao", "email": "asha@college.edu",
            "password": "s3cret-pass", "department": "CSE", "hostel": "H2"}
    body.update(overrides)
    return body


def error_code(response):
    return response.get_json()["error"]["code"]


# --- Registration -----------------------------------------------------------------

def test_register_accepts_college_usn_format(client):
    response = client.post(REGISTER, json=registration(usn="1BM26CS001"))
    assert response.status_code == 201
    assert response.get_json()["usn"] == "1BM26CS001"


@pytest.mark.parametrize("bad_usn", [
    "1BM2CS001",       # missing year digit
    "1BM26CSE001",     # branch too long for the agreed format
    "1BM26CS01",       # student number too short
    "1BM26cs001",      # lowercase is normalised before validation, so this is valid
    "1BM26-CS001",     # punctuation is not allowed
])
def test_register_rejects_usn_outside_college_format(client, bad_usn):
    if bad_usn == "1BM26cs001":
        pytest.skip("Registration intentionally normalises USNs to uppercase.")
    response = client.post(REGISTER, json=registration(usn=bad_usn))
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


def test_register_creates_student(client, app):
    response = client.post(REGISTER, json=registration())
    assert response.status_code == 201
    data = response.get_json()
    assert data == {"id": data["id"], "usn": "1AB21CS042", "full_name": "Asha Rao"}

    with app.app_context():
        row = get_db().execute("SELECT * FROM students WHERE id = ?", (data["id"],)).fetchone()
        assert row["email"] == "asha@college.edu"
        assert row["department"] == "CSE" and row["hostel"] == "H2"
        assert row["password_hash"] != "s3cret-pass"  # stored hashed, never plain text


def test_register_issues_first_qr_token(client, app):
    student_id = client.post(REGISTER, json=registration()).get_json()["id"]
    with app.app_context():
        tokens = get_db().execute(
            "SELECT token FROM qr_tokens WHERE student_id = ? AND revoked_at IS NULL",
            (student_id,)).fetchall()
    assert len(tokens) == 1


def test_register_normalises_usn_and_email(client, app):
    response = client.post(REGISTER, json=registration(usn=" 1ab21cs042 ", email="Asha@College.EDU"))
    assert response.status_code == 201
    assert response.get_json()["usn"] == "1AB21CS042"
    with app.app_context():
        email = get_db().execute("SELECT email FROM students").fetchone()["email"]
    assert email == "asha@college.edu"


def test_register_department_and_hostel_are_optional(client):
    body = registration()
    del body["department"], body["hostel"]
    assert client.post(REGISTER, json=body).status_code == 201


@pytest.mark.parametrize("overrides", [
    {"usn": ""},
    {"usn": "AB"},
    {"usn": "1AB21-CS042"},
    {"usn": 12345},
    {"full_name": "   "},
    {"email": "not-an-email"},
    {"email": None},
    {"password": "short"},
    {"password": 12345678},
    {"department": 5},
])
def test_register_rejects_bad_input(client, overrides):
    response = client.post(REGISTER, json=registration(**overrides))
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


def test_register_rejects_non_json_body(client):
    response = client.post(REGISTER, data="usn=1AB21CS042")
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


def test_register_duplicate_usn(client):
    client.post(REGISTER, json=registration())
    response = client.post(REGISTER, json=registration(usn="1ab21cs042", email="other@college.edu"))
    assert response.status_code == 409
    assert error_code(response) == "usn_taken"


def test_register_duplicate_email(client):
    client.post(REGISTER, json=registration())
    response = client.post(REGISTER, json=registration(usn="1AB21CS999", email="ASHA@college.edu"))
    assert response.status_code == 409
    assert error_code(response) == "email_taken"


# --- Login --------------------------------------------------------------------------

def test_student_login_and_me(client, make_student):
    student_id = make_student()
    response = client.post(LOGIN, json={"role": "student", "identifier": "1ab21cs042",
                                        "password": DEFAULT_PASSWORD})
    assert response.status_code == 200
    assert response.get_json() == {"id": student_id, "role": "student", "name": "Asha Rao"}

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.get_json() == {"id": student_id, "role": "student", "name": "Asha Rao"}


def test_staff_login(client, make_staff):
    staff_id = make_staff()
    response = client.post(LOGIN, json={"role": "staff", "identifier": "kitchen1",
                                        "password": DEFAULT_PASSWORD})
    assert response.status_code == 200
    assert response.get_json() == {"id": staff_id, "role": "staff", "name": "Ravi Kumar"}


def test_manager_logs_in_as_staff(client, make_staff):
    make_staff(username="boss", role="manager")
    response = client.post(LOGIN, json={"role": "staff", "identifier": "boss",
                                        "password": DEFAULT_PASSWORD})
    assert response.status_code == 200
    assert response.get_json()["role"] == "staff"


@pytest.mark.parametrize("body", [
    {"role": "student", "identifier": "1AB21CS042", "password": "wrong-password"},
    {"role": "student", "identifier": "9ZZ99ZZ999", "password": DEFAULT_PASSWORD},
    {"role": "staff", "identifier": "1AB21CS042", "password": DEFAULT_PASSWORD},  # wrong table
])
def test_login_invalid_credentials(client, make_student, body):
    make_student()
    response = client.post(LOGIN, json=body)
    assert response.status_code == 401
    assert error_code(response) == "invalid_credentials"
    assert client.get("/api/auth/me").status_code == 401


def test_login_inactive_student(client, make_student):
    make_student(is_active=False)
    response = client.post(LOGIN, json={"role": "student", "identifier": "1AB21CS042",
                                        "password": DEFAULT_PASSWORD})
    assert response.status_code == 403
    assert error_code(response) == "account_inactive"


def test_login_inactive_staff(client, make_staff):
    make_staff(is_active=False)
    response = client.post(LOGIN, json={"role": "staff", "identifier": "kitchen1",
                                        "password": DEFAULT_PASSWORD})
    assert response.status_code == 403
    assert error_code(response) == "account_inactive"


@pytest.mark.parametrize("body", [
    {"role": "admin", "identifier": "x", "password": "y"},
    {"role": "student", "identifier": "", "password": "y"},
    {"role": "student", "identifier": "1AB21CS042"},
    "not an object",
])
def test_login_rejects_bad_input(client, body):
    response = client.post(LOGIN, json=body)
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


# --- Logout and /me --------------------------------------------------------------------

def test_me_requires_login(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert error_code(response) == "unauthorized"


def test_logout_clears_session(client, login_as):
    login_as("student")
    assert client.get("/api/auth/me").status_code == 200

    response = client.post("/api/auth/logout")
    assert response.status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_logout_when_not_logged_in_is_harmless(client):
    assert client.post("/api/auth/logout").status_code == 200


def test_deactivated_account_loses_access(client, app, login_as):
    student_id = login_as("student")
    with app.app_context():
        db = get_db()
        db.execute("UPDATE students SET is_active = 0 WHERE id = ?", (student_id,))
        db.commit()
    response = client.get("/api/auth/me")
    assert response.status_code == 403
    assert error_code(response) == "account_inactive"


# --- Role-based access control ---------------------------------------------------------

@pytest.fixture
def protected_client(app, client):
    """Adds throwaway test-only routes guarded by each role, before any request is made."""
    bp = Blueprint("rbac_test", __name__)

    @bp.get("/student-only")
    @login_required("student")
    def student_only():
        return {"ok": True}

    @bp.get("/staff-only")
    @login_required("staff")
    def staff_only():
        return {"ok": True}

    @bp.get("/manager-only")
    @login_required("manager")
    def manager_only():
        return {"ok": True}

    app.register_blueprint(bp, url_prefix="/test")
    return client


# Expected status for (logged-in role, route). None = not logged in.
ACCESS = [
    (None, "student-only", 401), (None, "staff-only", 401), (None, "manager-only", 401),
    ("student", "student-only", 200), ("student", "staff-only", 403), ("student", "manager-only", 403),
    ("staff", "student-only", 403), ("staff", "staff-only", 200), ("staff", "manager-only", 403),
    ("manager", "student-only", 403), ("manager", "staff-only", 200), ("manager", "manager-only", 200),
]


@pytest.mark.parametrize("role, route, expected", ACCESS)
def test_role_access(protected_client, login_as, role, route, expected):
    if role:
        login_as(role)
    response = protected_client.get(f"/test/{route}")
    assert response.status_code == expected
    if expected == 403:
        assert error_code(response) == "forbidden"
    if expected == 401:
        assert error_code(response) == "unauthorized"


def test_tampered_session_role_is_rejected(protected_client):
    with protected_client.session_transaction() as sess:
        sess["user_id"] = 1
        sess["role"] = "admin"
    assert protected_client.get("/test/student-only").status_code == 401


def test_unknown_role_in_decorator_is_a_programming_error():
    with pytest.raises(ValueError):
        login_required("admin")
