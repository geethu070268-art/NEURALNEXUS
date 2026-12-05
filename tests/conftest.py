"""Pytest fixtures: app with TestConfig, fresh schema per test, client. Owner: Dev C."""
import pytest

from app import create_app
from app.db import get_db, init_db


@pytest.fixture
def app(tmp_path):
    """A fresh app with a freshly initialised database for every test.

    TestConfig says ":memory:", but every new sqlite3 connection to ":memory:" is a separate,
    empty database, and each request opens its own connection. So tests use a throwaway file
    in pytest's tmp_path instead: still fresh per test, and deleted by pytest afterwards.
    """
    app = create_app("app.config.TestConfig")
    app.config["DATABASE"] = str(tmp_path / "test.db")
    with app.app_context():
        init_db()
    yield app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def runner(app):
    """Runs Flask CLI commands such as init-db against the test app."""
    return app.test_cli_runner()


# --- Account helpers (shared by every test file; see TEAM_GUIDE.md §6) -------------------

DEFAULT_PASSWORD = "correct-horse-1"


@pytest.fixture
def make_student(app):
    """Create a student straight in the database. Returns the new student's id."""
    from app.services.auth_service import register_student

    def _make(usn="1AB21CS042", full_name="Asha Rao", email=None, password=DEFAULT_PASSWORD,
              is_active=True):
        with app.app_context():
            student = register_student(usn, full_name, email or f"{usn.lower()}@college.edu", password)
            if not is_active:
                db = get_db()
                db.execute("UPDATE students SET is_active = 0 WHERE id = ?", (student["id"],))
                db.commit()
        return student["id"]
    return _make


@pytest.fixture
def make_staff(app):
    """Create a canteen staff user (role "staff" or "manager"). Returns the new id.

    Stands in for `flask create-staff` until Dev B implements it.
    """
    from werkzeug.security import generate_password_hash

    def _make(username="kitchen1", full_name="Ravi Kumar", password=DEFAULT_PASSWORD,
              role="staff", is_active=True):
        with app.app_context():
            db = get_db()
            cur = db.execute(
                "INSERT INTO staff_users (username, full_name, password_hash, role, is_active) "
                "VALUES (?, ?, ?, ?, ?)",
                (username, full_name, generate_password_hash(password), role, int(is_active)),
            )
            db.commit()
        return cur.lastrowid
    return _make


@pytest.fixture
def login_as(client, make_student, make_staff):
    """Create an account of the given role and log the test client in as it.

    login_as("student") / login_as("staff") / login_as("manager"). Returns the account id.
    """
    def _login(role):
        if role == "student":
            user_id = make_student()
            identifier, login_role = "1AB21CS042", "student"
        else:
            user_id = make_staff(username=role + "1", role=role)
            identifier, login_role = role + "1", "staff"
        response = client.post("/api/auth/login", json={
            "role": login_role, "identifier": identifier, "password": DEFAULT_PASSWORD})
        assert response.status_code == 200, response.get_json()
        return user_id
    return _login
