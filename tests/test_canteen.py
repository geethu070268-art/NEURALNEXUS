"""Tests for the Dev B canteen APIs in docs/API.md §3."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.db import get_db
from app.services import meal_window
from app.services.forecast_service import generate
from app.services.meal_plan_service import submit_plan, today_ist
from conftest import DEFAULT_PASSWORD

SCAN = "/api/canteen/scan"


def error_code(response):
    return response.get_json()["error"]["code"]


def token_for(app, student_id):
    with app.app_context():
        row = get_db().execute(
            "SELECT token FROM qr_tokens WHERE student_id = ? AND revoked_at IS NULL",
            (student_id,),
        ).fetchone()
    return row["token"]


def set_active_window(monkeypatch, meal_type="lunch", meal_date=None):
    meal_date = meal_date or today_ist().isoformat()
    monkeypatch.setattr(meal_window, "current_meal", lambda now=None: (meal_date, meal_type))
    return meal_date


def next_monday():
    today = today_ist()
    return today + timedelta(days=7 - today.weekday())


def test_current_meal_uses_ist_and_inclusive_start_exclusive_end(app):
    with app.app_context():
        ist = ZoneInfo("Asia/Kolkata")
        assert meal_window.current_meal(datetime(2026, 12, 5, 7, 0, tzinfo=ist)) == (
            "2026-12-05", "breakfast"
        )
        assert meal_window.current_meal(datetime(2026, 12, 5, 10, 0, tzinfo=ist)) is None
        # 01:30 UTC is 07:00 in Kolkata.
        utc = ZoneInfo("UTC")
        assert meal_window.current_meal(datetime(2026, 12, 5, 1, 30, tzinfo=utc)) == (
            "2026-12-05", "breakfast"
        )


def test_scan_records_collection_and_resolves_student(client, app, make_student, login_as,
                                                       monkeypatch):
    student_id = make_student()
    staff_id = login_as("staff")
    meal_date = set_active_window(monkeypatch)

    response = client.post(SCAN, json={"token": token_for(app, student_id), "meal_type": "lunch"})

    assert response.status_code == 201
    assert response.get_json() == {
        "status": "collected",
        "collection_id": response.get_json()["collection_id"],
        "student": {"usn": "1AB21CS042", "full_name": "Asha Rao"},
        "meal_date": meal_date,
        "meal_type": "lunch",
        "had_planned": False,
    }
    with app.app_context():
        row = get_db().execute("SELECT * FROM meal_collections").fetchone()
    assert row["student_id"] == student_id
    assert row["scanned_by"] == staff_id
    assert row["meal_type"] == "lunch" and row["meal_date"] == meal_date
    assert row["collected_at"].startswith(meal_date + " ")


def test_scan_defaults_to_meal_in_current_window(client, app, make_student, login_as, monkeypatch):
    student_id = make_student()
    login_as("staff")
    meal_date = set_active_window(monkeypatch, "breakfast")

    response = client.post(SCAN, json={"token": token_for(app, student_id)})

    assert response.status_code == 201
    assert response.get_json()["meal_type"] == "breakfast"
    assert response.get_json()["meal_date"] == meal_date


def test_scan_reports_had_planned_from_submitted_plan(client, app, make_student, login_as,
                                                       monkeypatch):
    student_id = make_student()
    staff_id = login_as("staff")
    monday = next_monday()
    meal_date = monday.isoformat()
    with app.app_context():
        submit_plan(student_id, meal_date, [{
            "meal_date": meal_date, "meal_type": "lunch", "will_attend": True,
        }])
    set_active_window(monkeypatch, "lunch", meal_date)

    response = client.post(SCAN, json={"token": token_for(app, student_id), "meal_type": "lunch"})

    assert response.status_code == 201
    assert response.get_json()["had_planned"] is True


def test_scan_duplicate_returns_original_collection_time(client, app, make_student, login_as,
                                                         monkeypatch):
    student_id = make_student()
    login_as("staff")
    set_active_window(monkeypatch)
    token = token_for(app, student_id)
    first = client.post(SCAN, json={"token": token, "meal_type": "lunch"})
    first_time = get_db_time(app, first.get_json()["collection_id"])

    duplicate = client.post(SCAN, json={"token": token, "meal_type": "lunch"})

    assert duplicate.status_code == 409
    assert error_code(duplicate) == "already_collected"
    assert duplicate.get_json()["error"]["collected_at"] == first_time


def get_db_time(app, collection_id):
    with app.app_context():
        row = get_db().execute(
            "SELECT collected_at FROM meal_collections WHERE id = ?", (collection_id,)
        ).fetchone()
    return row["collected_at"]


def test_scan_rejects_invalid_or_revoked_token(client, app, make_student, login_as, monkeypatch):
    student_id = make_student()
    login_as("staff")
    set_active_window(monkeypatch)
    token = token_for(app, student_id)
    with app.app_context():
        get_db().execute("UPDATE qr_tokens SET revoked_at = '2026-01-01 00:00:00' WHERE token = ?", (token,))
        get_db().commit()

    response = client.post(SCAN, json={"token": token, "meal_type": "lunch"})
    unknown = client.post(SCAN, json={"token": "not-a-token", "meal_type": "lunch"})

    assert response.status_code == unknown.status_code == 404
    assert error_code(response) == error_code(unknown) == "invalid_token"


def test_scan_rejects_inactive_student(client, app, make_student, login_as, monkeypatch):
    student_id = make_student(is_active=False)
    login_as("staff")
    set_active_window(monkeypatch)

    response = client.post(SCAN, json={"token": token_for(app, student_id), "meal_type": "lunch"})

    assert response.status_code == 403
    assert error_code(response) == "account_inactive"


@pytest.mark.parametrize("slot,requested", [(None, "lunch"), ("breakfast", "lunch")])
def test_scan_rejects_closed_meal_window(client, app, make_student, login_as, monkeypatch,
                                         slot, requested):
    student_id = make_student()
    login_as("staff")
    if slot is None:
        monkeypatch.setattr(meal_window, "current_meal", lambda now=None: None)
    else:
        set_active_window(monkeypatch, slot)

    response = client.post(
        SCAN, json={"token": token_for(app, student_id), "meal_type": requested}
    )

    assert response.status_code == 422
    assert error_code(response) == "outside_meal_window"


@pytest.mark.parametrize("body", [None, {}, {"token": "  "}, {"token": 123},
                                   {"token": "x", "meal_type": "snack"}])
def test_scan_validates_request(client, login_as, body):
    login_as("staff")
    response = client.post(SCAN, json=body)
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


def test_scan_requires_staff_login(client, login_as):
    assert client.post(SCAN, json={"token": "x"}).status_code == 401
    login_as("student")
    response = client.post(SCAN, json={"token": "x"})
    assert response.status_code == 403
    assert error_code(response) == "forbidden"


def test_list_collections_filters_by_session_and_excludes_voided(client, app, make_student,
                                                                 login_as, monkeypatch):
    student_a = make_student()
    student_b = make_student(usn="1AB21CS043", full_name="Ben Das")
    login_as("staff")
    meal_date = set_active_window(monkeypatch)
    client.post(SCAN, json={"token": token_for(app, student_a), "meal_type": "lunch"})
    client.post(SCAN, json={"token": token_for(app, student_b), "meal_type": "lunch"})

    response = client.get(f"/api/canteen/collections?date={meal_date}&meal_type=lunch")

    assert response.status_code == 200
    rows = response.get_json()["collections"]
    assert len(rows) == 2
    assert [row["student"]["usn"] for row in rows] == ["1AB21CS042", "1AB21CS043"]
    assert all(row["meal_date"] == meal_date and row["meal_type"] == "lunch" for row in rows)


def test_list_collections_validates_query(client, login_as):
    login_as("staff")
    for query in ("", "?date=2026-12-05", "?date=2026-13-01&meal_type=lunch",
                  "?date=2026-12-05&meal_type=snack"):
        response = client.get("/api/canteen/collections" + query)
        assert response.status_code == 400
        assert error_code(response) == "validation_error"


def test_summary_combines_collections_plans_forecast_and_preparation(
        client, app, make_student, login_as, monkeypatch):
    student_id = make_student()
    login_as("staff")
    monday = next_monday()
    meal_date = monday.isoformat()
    with app.app_context():
        submit_plan(student_id, meal_date, [{
            "meal_date": meal_date, "meal_type": "lunch", "will_attend": True,
        }])
    with app.app_context():
        forecast = generate(meal_date, "lunch")
    set_active_window(monkeypatch, "lunch", meal_date)
    scan = client.post(SCAN, json={"token": token_for(app, student_id), "meal_type": "lunch"})
    prep = client.put(f"/api/canteen/preparations/{meal_date}/lunch", json={
        "servings_prepared": 12, "servings_leftover": 2, "menu_notes": "Demo lunch",
    })

    response = client.get(f"/api/canteen/collections/summary?date={meal_date}")

    assert scan.status_code == 201 and prep.status_code == 200
    data = response.get_json()
    assert response.status_code == 200 and data["date"] == meal_date
    assert [row["meal_type"] for row in data["meals"]] == ["breakfast", "lunch", "dinner"]
    assert data["meals"][1] == {
        "meal_type": "lunch", "collected": 1, "planned_yes": 1,
        "forecast": forecast["predicted_count"], "prepared": 12,
    }
    assert data["meals"][0]["collected"] == 0
    assert data["meals"][0]["forecast"] is None


def test_summary_requires_iso_date(client, login_as):
    login_as("staff")
    for query in ("", "?date=not-a-date", "?date=2026-2-05"):
        response = client.get("/api/canteen/collections/summary" + query)
        assert response.status_code == 400
        assert error_code(response) == "validation_error"


def test_staff_cannot_void_collection_but_manager_can(client, app, make_student, login_as,
                                                      monkeypatch):
    student_id = make_student()
    login_as("staff")
    set_active_window(monkeypatch)
    scanned = client.post(SCAN, json={"token": token_for(app, student_id), "meal_type": "lunch"})
    collection_id = scanned.get_json()["collection_id"]

    forbidden = client.delete(f"/api/canteen/collections/{collection_id}")
    assert forbidden.status_code == 403
    assert error_code(forbidden) == "forbidden"

    client.post("/api/auth/logout")
    login_as("manager")
    response = client.delete(f"/api/canteen/collections/{collection_id}")
    again = client.delete(f"/api/canteen/collections/{collection_id}")

    assert response.status_code == 200
    assert response.get_json()["id"] == collection_id
    assert response.get_json()["voided_at"]
    assert again.get_json() == response.get_json()
    with app.app_context():
        row = get_db().execute(
            "SELECT voided_by FROM meal_collections WHERE id = ?", (collection_id,)
        ).fetchone()
    assert row["voided_by"] is not None


def test_void_missing_collection_returns_not_found(client, login_as):
    login_as("manager")
    response = client.delete("/api/canteen/collections/999")
    assert response.status_code == 404
    assert error_code(response) == "not_found"


def test_upsert_preparation_and_list_in_date_range(client, app, login_as):
    login_as("staff")
    meal_date = (today_ist() + timedelta(days=1)).isoformat()

    created = client.put(f"/api/canteen/preparations/{meal_date}/lunch", json={
        "servings_prepared": 350,
    })
    updated = client.put(f"/api/canteen/preparations/{meal_date}/lunch", json={
        "servings_prepared": 350, "servings_leftover": 30, "menu_notes": "Rice and curry",
    })
    listed = client.get(f"/api/canteen/preparations?from={meal_date}&to={meal_date}")

    assert created.status_code == updated.status_code == 200
    assert created.get_json()["servings_leftover"] is None
    assert updated.get_json() == {
        "meal_date": meal_date, "meal_type": "lunch", "servings_prepared": 350,
        "servings_leftover": 30, "menu_notes": "Rice and curry",
        "updated_at": updated.get_json()["updated_at"],
    }
    assert listed.status_code == 200
    assert listed.get_json()["preparations"] == [updated.get_json()]
    with app.app_context():
        row = get_db().execute(
            "SELECT recorded_by FROM meal_preparations WHERE meal_date = ? AND meal_type = 'lunch'",
            (meal_date,),
        ).fetchone()
    assert row["recorded_by"] is not None


@pytest.mark.parametrize("meal_date,meal_type,body", [
    ("2026-13-01", "lunch", {"servings_prepared": 10}),
    ("2026-12-05", "snack", {"servings_prepared": 10}),
    ("2026-12-05", "lunch", {}),
    ("2026-12-05", "lunch", {"servings_prepared": -1}),
    ("2026-12-05", "lunch", {"servings_prepared": True}),
    ("2026-12-05", "lunch", {"servings_prepared": 10, "servings_leftover": -1}),
    ("2026-12-05", "lunch", {"servings_prepared": 10, "servings_leftover": "2"}),
    ("2026-12-05", "lunch", {"servings_prepared": 10, "menu_notes": 4}),
    ("2026-12-05", "lunch", "not-json-object"),
])
def test_upsert_preparation_validates_fields(client, login_as, meal_date, meal_type, body):
    login_as("staff")
    response = client.put(f"/api/canteen/preparations/{meal_date}/{meal_type}", json=body)
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


def test_preparation_list_validates_date_range(client, login_as):
    login_as("staff")
    for query in ("?from=2026-13-01", "?to=not-a-date", "?from=2026-12-06&to=2026-12-05"):
        response = client.get("/api/canteen/preparations" + query)
        assert response.status_code == 400
        assert error_code(response) == "validation_error"


def test_staff_can_create_but_cannot_edit_old_preparation_and_manager_can(
        client, app, make_staff, login_as):
    staff_id = make_staff()
    old_date = (today_ist() - timedelta(days=3)).isoformat()
    with app.app_context():
        db = get_db()
        db.execute(
            "INSERT INTO meal_preparations (meal_date, meal_type, servings_prepared, recorded_by) "
            "VALUES (?, 'lunch', 100, ?)",
            (old_date, staff_id),
        )
        db.commit()

    login_as("staff")
    created = client.put(f"/api/canteen/preparations/{old_date}/breakfast", json={
        "servings_prepared": 25,
    })
    assert created.status_code == 200
    forbidden = client.put(f"/api/canteen/preparations/{old_date}/lunch", json={
        "servings_prepared": 110,
    })
    assert forbidden.status_code == 403
    assert error_code(forbidden) == "forbidden"

    client.post("/api/auth/logout")
    login_as("manager")
    allowed = client.put(f"/api/canteen/preparations/{old_date}/lunch", json={
        "servings_prepared": 110, "servings_leftover": 10,
    })
    assert allowed.status_code == 200
    assert allowed.get_json()["servings_prepared"] == 110


def test_preparation_endpoints_require_staff(client, login_as):
    assert client.get("/api/canteen/preparations").status_code == 401
    login_as("student")
    response = client.put("/api/canteen/preparations/2026-12-05/lunch", json={
        "servings_prepared": 10,
    })
    assert response.status_code == 403
    assert error_code(response) == "forbidden"


def test_canteen_pages_redirect_to_login_and_render_for_staff(client, login_as):
    dashboard = client.get("/canteen")
    assert dashboard.status_code == 302
    assert dashboard.headers["Location"].endswith("/canteen/login")

    login_as("staff")
    login_redirect = client.get("/canteen/login")
    assert login_redirect.status_code == 302
    assert login_redirect.headers["Location"].endswith("/canteen/dashboard")
    for path in ("/canteen", "/canteen/scan", "/canteen/preparations"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert b"NEURALNEXUS" in response.data


def test_create_staff_cli_creates_login_account(runner, client):
    result = runner.invoke(
        args=["create-staff", "demo-kitchen", "--name", "Demo Kitchen"],
        input="correct-horse-1\ncorrect-horse-1\n",
    )
    assert result.exit_code == 0, result.output
    assert "Created staff account 'demo-kitchen'" in result.output

    login = client.post("/api/auth/login", json={
        "role": "staff", "identifier": "demo-kitchen", "password": "correct-horse-1",
    })
    assert login.status_code == 200
    assert login.get_json()["name"] == "Demo Kitchen"


def test_full_canteen_workflow_scan_preparation_and_summary(
        client, app, make_student, login_as, monkeypatch):
    student_id = make_student(usn="1AB21CS042", full_name="Asha Rao")
    login_as("staff")
    meal_date = set_active_window(monkeypatch, "lunch")
    token = token_for(app, student_id)

    scan = client.post(SCAN, json={"token": token, "meal_type": "lunch"})
    assert scan.status_code == 201
    scanned = scan.get_json()
    assert scanned["student"] == {"usn": "1AB21CS042", "full_name": "Asha Rao"}

    collection_list = client.get(
        f"/api/canteen/collections?date={meal_date}&meal_type=lunch"
    )
    assert collection_list.status_code == 200
    collection = collection_list.get_json()["collections"][0]
    assert collection["id"] == scanned["collection_id"]
    assert collection["student"] == scanned["student"]
    assert collection["collected_at"]

    preparation = client.put(
        f"/api/canteen/preparations/{meal_date}/lunch",
        json={
            "servings_prepared": 12,
            "servings_leftover": 2,
            "menu_notes": "Demo lunch",
        },
    )
    assert preparation.status_code == 200
    assert preparation.get_json()["servings_prepared"] == 12

    summary = client.get(f"/api/canteen/collections/summary?date={meal_date}")
    assert summary.status_code == 200
    lunch = next(row for row in summary.get_json()["meals"] if row["meal_type"] == "lunch")
    assert lunch["collected"] == 1
    assert lunch["prepared"] == 12

    duplicate = client.post(SCAN, json={"token": token, "meal_type": "lunch"})
    assert duplicate.status_code == 409
    assert error_code(duplicate) == "already_collected"
    assert duplicate.get_json()["error"]["collected_at"] == collection["collected_at"]
