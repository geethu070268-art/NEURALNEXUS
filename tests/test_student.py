"""Tests for /api/student. Add one test per endpoint in docs/API.md.

Meal plans: dates are computed from the real Asia/Kolkata "today", because the database
trigger that rejects past weeks uses the real clock too.
"""
import sqlite3
from datetime import timedelta

import pytest

from app.db import get_db
from app.services import meal_plan_service
from app.services.meal_plan_service import MealPlanError, today_ist
from conftest import DEFAULT_PASSWORD


def next_monday(weeks_ahead=1):
    """This week's Monday plus `weeks_ahead` weeks (Asia/Kolkata). 1 = next week."""
    today = today_ist()
    this_monday = today - timedelta(days=today.weekday())
    return this_monday + timedelta(weeks=weeks_ahead)


def url(monday):
    return f"/api/student/meal-plans/{monday}"


def item(monday, day, meal_type, will_attend):
    return {"meal_date": str(monday + timedelta(days=day)), "meal_type": meal_type,
            "will_attend": will_attend}


def error_code(response):
    return response.get_json()["error"]["code"]


@pytest.fixture
def student(login_as):
    return login_as("student")


# --- GET -------------------------------------------------------------------------------------

def test_get_without_plan_for_upcoming_week(client, student):
    monday = next_monday()
    response = client.get(url(monday))
    assert response.status_code == 200
    assert response.get_json() == {"week_start": str(monday), "submitted": False,
                                   "can_submit": True, "submitted_at": None, "items": []}


def test_get_without_plan_for_current_week_cannot_submit(client, student):
    response = client.get(url(next_monday(weeks_ahead=0)))
    assert response.status_code == 200
    assert response.get_json()["can_submit"] is False


@pytest.mark.parametrize("week_start", ["2026-12-08", "2026-13-01", "not-a-date", "20261207"])
def test_get_rejects_non_monday(client, student, week_start):
    response = client.get(url(week_start))
    assert response.status_code == 400
    assert error_code(response) == "not_a_monday"


# --- POST: valid submissions ---------------------------------------------------------------

def test_submit_valid_plan(client, student):
    monday = next_monday()
    items = [item(monday, 1, "dinner", True), item(monday, 0, "lunch", False),
             item(monday, 0, "breakfast", True)]
    response = client.post(url(monday), json={"items": items})
    assert response.status_code == 201

    data = response.get_json()
    assert data["week_start"] == str(monday)
    assert data["submitted"] is True and data["can_submit"] is False
    assert data["submitted_at"]  # "YYYY-MM-DD HH:MM:SS"
    # Returned sorted by date, then breakfast -> lunch -> dinner; meals left out stay "no answer".
    assert data["items"] == [item(monday, 0, "breakfast", True), item(monday, 0, "lunch", False),
                             item(monday, 1, "dinner", True)]

    assert client.get(url(monday)).get_json() == data  # GET returns the same plan


def test_submit_full_week(client, student):
    monday = next_monday(weeks_ahead=2)
    items = [item(monday, day, meal, day % 2 == 0)
             for day in range(7) for meal in ("breakfast", "lunch", "dinner")]
    response = client.post(url(monday), json={"items": items})
    assert response.status_code == 201
    assert len(response.get_json()["items"]) == 21


# --- POST: invalid dates ---------------------------------------------------------------------

@pytest.mark.parametrize("week_start", ["2026-12-08", "2026-02-30", "next-week"])
def test_submit_rejects_non_monday(client, student, week_start):
    response = client.post(url(week_start), json={"items": []})
    assert response.status_code == 400
    assert error_code(response) == "not_a_monday"


@pytest.mark.parametrize("weeks_ahead", [0, -1, -10])  # this week's Monday and past weeks
def test_submit_rejects_week_already_started(client, student, weeks_ahead):
    monday = next_monday(weeks_ahead)
    response = client.post(url(monday), json={"items": [item(monday, 0, "lunch", True)]})
    assert response.status_code == 422
    assert error_code(response) == "week_already_started"


def test_submit_rejects_meal_date_outside_week(client, student):
    monday = next_monday()
    response = client.post(url(monday), json={"items": [item(monday, 7, "lunch", True)]})
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


# --- POST: bad bodies ------------------------------------------------------------------------

@pytest.mark.parametrize("make_body", [
    lambda m: {"items": []},
    lambda m: {},
    lambda m: "items",
    lambda m: {"items": "lunch"},
    lambda m: {"items": ["lunch"]},
    lambda m: {"items": [item(m, 0, "snack", True)]},
    lambda m: {"items": [item(m, 0, "lunch", "yes")]},
    lambda m: {"items": [item(m, 0, "lunch", 1)]},
    lambda m: {"items": [item(m, -1, "lunch", True)]},
    lambda m: {"items": [{"meal_date": "tomorrow", "meal_type": "lunch", "will_attend": True}]},
    lambda m: {"items": [item(m, 0, "lunch", True), item(m, 0, "lunch", False)]},
])
def test_submit_rejects_bad_body(client, student, make_body):
    monday = next_monday()
    response = client.post(url(monday), json=make_body(monday))
    assert response.status_code == 400
    assert error_code(response) == "validation_error"
    # Nothing was saved, so the student can still submit.
    assert client.get(url(monday)).get_json()["can_submit"] is True


# --- Duplicate submissions and locking -----------------------------------------------------

def test_second_submission_is_rejected_and_first_kept(client, student):
    monday = next_monday()
    first = client.post(url(monday), json={"items": [item(monday, 0, "lunch", True)]}).get_json()

    response = client.post(url(monday), json={"items": [item(monday, 0, "lunch", False),
                                                         item(monday, 1, "dinner", True)]})
    assert response.status_code == 409
    assert error_code(response) == "plan_already_submitted"
    assert client.get(url(monday)).get_json() == first  # unchanged


def test_no_edit_or_delete_routes(client, student):
    monday = next_monday()
    client.post(url(monday), json={"items": [item(monday, 0, "lunch", True)]})
    for method in (client.put, client.patch, client.delete):
        assert method(url(monday), json={"items": []}).status_code == 405


def test_database_locks_submitted_plan(client, app, student):
    """Even code that bypasses the API cannot change a submitted plan (triggers in schema.sql)."""
    monday = next_monday()
    client.post(url(monday), json={"items": [item(monday, 0, "lunch", True)]})

    attempts = [
        "UPDATE meal_plans SET week_start = week_start",
        "DELETE FROM meal_plans",
        "UPDATE meal_plan_items SET will_attend = 0",
        "DELETE FROM meal_plan_items",
        "INSERT INTO meal_plan_items (meal_plan_id, meal_date, meal_type, will_attend) "
        f"SELECT id, '{monday}', 'dinner', 1 FROM meal_plans",
    ]
    with app.app_context():
        db = get_db()
        for sql in attempts:
            with pytest.raises(sqlite3.IntegrityError, match="plan_locked"):
                db.execute(sql)
            db.rollback()


def test_service_rolls_back_whole_plan_on_error(app, make_student):
    """If any item fails inside the transaction, no header or items are left behind."""
    student_id = make_student()
    monday = next_monday()
    with app.app_context():
        with pytest.raises(MealPlanError) as caught:
            meal_plan_service.submit_plan(student_id, str(monday), [
                item(monday, 0, "lunch", True),
                item(monday, 9, "lunch", True),  # outside the week: trigger rejects it
            ])
        assert caught.value.code == "validation_error"
        db = get_db()
        assert db.execute("SELECT COUNT(*) FROM meal_plans").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM meal_plan_items").fetchone()[0] == 0


def test_service_database_rejects_past_week(app, make_student):
    """The trigger is a second line of defence behind the API's own date check."""
    student_id = make_student()
    monday = next_monday(weeks_ahead=-1)
    with app.app_context():
        with pytest.raises(MealPlanError) as caught:
            meal_plan_service.submit_plan(student_id, str(monday), [item(monday, 0, "lunch", True)])
    assert (caught.value.code, caught.value.status) == ("week_already_started", 422)


# --- Access control: own plans only ---------------------------------------------------------

def test_requires_login(client):
    monday = next_monday()
    assert client.get(url(monday)).status_code == 401
    assert client.post(url(monday), json={"items": []}).status_code == 401


def test_staff_cannot_use_student_meal_plans(client, login_as):
    login_as("staff")
    response = client.get(url(next_monday()))
    assert response.status_code == 403
    assert error_code(response) == "forbidden"


def test_students_only_see_their_own_plan(app, client, student, make_student):
    monday = next_monday()
    client.post(url(monday), json={"items": [item(monday, 0, "lunch", True)]})

    make_student(usn="1AB21CS043", full_name="Ben Das")
    other = app.test_client()
    other.post("/api/auth/login", json={"role": "student", "identifier": "1AB21CS043",
                                        "password": DEFAULT_PASSWORD})
    theirs = other.get(url(monday)).get_json()
    assert theirs["submitted"] is False and theirs["items"] == []

    # ...and the other student can still submit their own plan for the same week.
    assert other.post(url(monday), json={"items": [item(monday, 0, "lunch", False)]}).status_code == 201
    assert client.get(url(monday)).get_json()["items"][0]["will_attend"] is True


# --- Profile, QR and collection history ---------------------------------------------------

def test_register_sign_in_and_show_student_qr(client):
    registration = {
        "usn": "1BM26CS001", "full_name": "Asha Rao", "email": "asha@college.edu",
        "password": "student-pass-123",
    }
    created = client.post("/api/auth/student/register", json=registration)
    assert created.status_code == 201

    signed_in = client.post("/api/auth/login", json={
        "role": "student", "identifier": registration["usn"],
        "password": registration["password"],
    })
    assert signed_in.status_code == 200
    assert signed_in.get_json()["role"] == "student"

    qr_page = client.get("/student/qr")
    assert qr_page.status_code == 200
    assert b"student-qr-image" in qr_page.data

    metadata = client.get("/api/student/qr")
    assert metadata.status_code == 200
    assert metadata.get_json()["image_url"] == "/api/student/qr.png"
    image = client.get(metadata.get_json()["image_url"])
    assert image.status_code == 200
    assert image.mimetype == "image/png"
    assert image.data.startswith(b"\x89PNG\r\n\x1a\n")

def test_get_own_profile(client, student):
    response = client.get("/api/student/profile")
    assert response.status_code == 200
    assert response.get_json() == {
        "usn": "1AB21CS042", "full_name": "Asha Rao",
        "email": "1ab21cs042@college.edu", "department": None, "hostel": None,
    }


def test_profile_requires_student_login(client):
    assert client.get("/api/student/profile").status_code == 401
    assert client.patch("/api/student/profile", json={"full_name": "Asha Rao"}).status_code == 401


def test_patch_own_profile_and_password(client, student):
    response = client.patch("/api/student/profile", json={
        "full_name": "Asha Updated", "department": "CSE", "hostel": "H2",
        "password": "new-password-123",
    })
    assert response.status_code == 200
    assert response.get_json() == {
        "usn": "1AB21CS042", "full_name": "Asha Updated",
        "email": "1ab21cs042@college.edu", "department": "CSE", "hostel": "H2",
    }
    assert client.post("/api/auth/login", json={
        "role": "student", "identifier": "1AB21CS042", "password": "new-password-123",
    }).status_code == 200


@pytest.mark.parametrize("body", [None, {}, {"email": "new@example.edu"},
                                  {"full_name": " "}, {"full_name": 5},
                                  {"department": "x" * 51}, {"password": "short"}])
def test_patch_profile_rejects_invalid_fields(client, student, body):
    response = client.patch("/api/student/profile", json=body)
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


def test_get_qr_and_png(client, student):
    metadata = client.get("/api/student/qr")
    assert metadata.status_code == 200
    body = metadata.get_json()
    assert set(body) == {"token_id", "issued_at", "image_url"}
    assert body["image_url"] == "/api/student/qr.png"
    png = client.get(body["image_url"])
    assert png.status_code == 200
    assert png.mimetype == "image/png"
    assert png.data.startswith(b"\x89PNG\r\n\x1a\n")


def test_regenerate_qr_revokes_old_token(client, app, student):
    first = client.get("/api/student/qr").get_json()
    response = client.post("/api/student/qr/regenerate")
    assert response.status_code == 201
    second = response.get_json()
    assert second["token_id"] != first["token_id"]
    with app.app_context():
        db = get_db()
        rows = db.execute("SELECT revoked_at FROM qr_tokens ORDER BY id").fetchall()
        assert rows[0]["revoked_at"] is not None
        assert rows[1]["revoked_at"] is None


def test_my_collections_filters_dates_and_excludes_voided(client, app, student):
    with app.app_context():
        db = get_db()
        db.execute("INSERT INTO meal_collections (student_id, meal_date, meal_type) VALUES (?, ?, ?)",
                   (student, "2026-01-01", "lunch"))
        db.execute("INSERT INTO meal_collections (student_id, meal_date, meal_type, voided_at) VALUES (?, ?, ?, ?)",
                   (student, "2026-01-02", "dinner", "2026-01-02 12:00:00"))
        db.commit()
    response = client.get("/api/student/collections?from=2026-01-01&to=2026-01-03")
    assert response.status_code == 200
    assert len(response.get_json()["collections"]) == 1
    assert response.get_json()["collections"][0]["meal_type"] == "lunch"


def test_student_qr_and_collections_require_login(client):
    assert client.get("/api/student/qr").status_code == 401
    assert client.get("/api/student/qr.png").status_code == 401
    assert client.post("/api/student/qr/regenerate").status_code == 401
    assert client.get("/api/student/collections").status_code == 401


def test_my_collections_rejects_invalid_date(client, student):
    response = client.get("/api/student/collections?from=not-a-date")
    assert response.status_code == 400
    assert error_code(response) == "validation_error"
