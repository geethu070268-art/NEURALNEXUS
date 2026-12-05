"""Tests for /api/forecast and the forecast/baseline services. See docs/API.md §4, ARCHITECTURE §6.

How dates work in these tests
-----------------------------
The services take "today" from today_ist(). Most tests replace it with a fake today in
January 2030 (see `set_today`), so all "history" in late 2029 is in the past for the
services. Because those dates are still in the real future, the database triggers (which use
the real clock) happily accept the plans and forecasts we create.

Freezing is tested both ways: with the fake today (the service's own check) and with the real
clock (the triggers in schema.sql).
"""
import sqlite3
from collections import defaultdict
from datetime import date, timedelta

import pytest

from app.db import get_db
from app.services import baseline_service, forecast_service, meal_plan_service
from app.services.baseline_service import previous_same_weekdays
from app.services.forecast_service import ForecastFrozenError, predict

TARGET = date(2030, 1, 14)          # a Monday: the meal we forecast
FAKE_TODAY = date(2030, 1, 10)      # the Thursday before it


def weeks_before(meal_date, n):
    return (meal_date - timedelta(weeks=n)).isoformat()


def monday_of(day):
    day = date.fromisoformat(day) if isinstance(day, str) else day
    return (day - timedelta(days=day.weekday())).isoformat()


def error_code(response):
    return response.get_json()["error"]["code"]


@pytest.fixture
def set_today(monkeypatch):
    """set_today(date) makes the forecast and baseline services believe today is that date."""
    def _set(day):
        monkeypatch.setattr(forecast_service, "today_ist", lambda: day)
        monkeypatch.setattr(baseline_service, "today_ist", lambda: day)
    _set(FAKE_TODAY)
    return _set


class History:
    """Builds plans and collections. Call save() once everything is added."""

    def __init__(self, app):
        self.app = app
        self.next_usn = 0
        self.items = defaultdict(list)      # (student_id, week_start) -> plan items
        self.collections = []               # (student_id, meal_date, meal_type, voided)

    def new_student(self):
        self.next_usn += 1
        with self.app.app_context():
            db = get_db()
            cur = db.execute(
                "INSERT INTO students (usn, full_name, email, password_hash) VALUES (?, ?, ?, 'x')",
                (f"TEST{self.next_usn:05d}", f"Student {self.next_usn}", f"s{self.next_usn}@college.edu"),
            )
            db.commit()
        return cur.lastrowid

    def meal(self, meal_date, meal_type, yes=0, showed=0, no=0, no_shows_who_said_no=0,
             walk_ins=0, voided=0):
        """yes students plan YES, `showed` of them collect; `no` plan NO
        (`no_shows_who_said_no` of those collect anyway); `walk_ins` have no plan and collect;
        `voided` planned-YES students collect but the scan is voided."""
        meal_date = str(meal_date)
        for i in range(yes):
            sid = self.plan(meal_date, meal_type, True)
            if i < showed:
                self.collections.append((sid, meal_date, meal_type, False))
        for i in range(no):
            sid = self.plan(meal_date, meal_type, False)
            if i < no_shows_who_said_no:
                self.collections.append((sid, meal_date, meal_type, False))
        for _ in range(walk_ins):
            self.collections.append((self.new_student(), meal_date, meal_type, False))
        for _ in range(voided):
            sid = self.plan(meal_date, meal_type, True)
            self.collections.append((sid, meal_date, meal_type, True))

    def plan(self, meal_date, meal_type, will_attend, student_id=None):
        sid = student_id or self.new_student()
        self.items[(sid, monday_of(meal_date))].append(
            {"meal_date": meal_date, "meal_type": meal_type, "will_attend": will_attend})
        return sid

    def save(self):
        with self.app.app_context():
            for (sid, week_start), items in self.items.items():
                meal_plan_service.submit_plan(sid, week_start, items)
            db = get_db()
            for sid, meal_date, meal_type, voided in self.collections:
                db.execute(
                    "INSERT INTO meal_collections (student_id, meal_date, meal_type, voided_at) "
                    "VALUES (?, ?, ?, ?)",
                    (sid, meal_date, meal_type, "2030-01-01 00:00:00" if voided else None),
                )
            db.commit()
        self.items.clear()
        self.collections.clear()


@pytest.fixture
def history(app):
    return History(app)


@pytest.fixture
def staff(login_as):
    return login_as("staff")


def show_rate(app, meal_date=TARGET, meal_type="lunch"):
    with app.app_context():
        return forecast_service.show_rate(str(meal_date), meal_type)


def baseline(app, meal_date=TARGET, meal_type="lunch"):
    with app.app_context():
        return baseline_service.baseline_count(str(meal_date), meal_type)


# --- Pure helpers ---------------------------------------------------------------------------

def test_previous_same_weekdays_example_from_docstring():
    assert previous_same_weekdays(date(2026, 12, 14), 4, today=date(2026, 12, 5)) == [
        "2026-11-30", "2026-11-23", "2026-11-16", "2026-11-09"]


def test_previous_same_weekdays_never_includes_today_or_future():
    dates = previous_same_weekdays(date(2030, 1, 14), 8, today=date(2030, 1, 7))  # today is Monday
    assert dates[0] == "2029-12-31"   # today's own meal isn't history yet
    assert len(dates) == 8 and all(date.fromisoformat(d).weekday() == 0 for d in dates)


@pytest.mark.parametrize("planned, rate, expected", [
    (240, 0.95, 228),     # API.md example
    (5, 0.5, 3),          # 2.5 rounds up (Python's round() would give 2)
    (10, 0.85, 9),        # 8.5 rounds up
    (0, 0.9, 0),
])
def test_predict_rounds_half_up(planned, rate, expected):
    assert predict(planned, rate) == expected


# --- Show-up rate ---------------------------------------------------------------------------

def test_show_rate_from_history(app, set_today, history):
    history.meal(weeks_before(TARGET, 1), "lunch", yes=10, showed=8)
    history.meal(weeks_before(TARGET, 2), "lunch", yes=20, showed=18)
    history.meal(weeks_before(TARGET, 3), "lunch", yes=10, showed=6)
    history.save()
    assert show_rate(app) == {"show_rate": 0.8, "show_rate_source": "historical",
                              "history_samples": 3}  # (8 + 18 + 6) / (10 + 20 + 10)


def test_show_rate_ignores_walk_ins_and_students_who_said_no(app, set_today, history):
    """Only planned-YES students who collected count. Plain 'collections / planned' would be
    (8+50+5)/10 = 6.3 here; the documented rate stays 0.8."""
    for n in (1, 2, 3):
        history.meal(weeks_before(TARGET, n), "lunch", yes=10, showed=8,
                     no=5, no_shows_who_said_no=5, walk_ins=50)
    history.save()
    assert show_rate(app)["show_rate"] == 0.8


def test_show_rate_ignores_voided_scans(app, set_today, history):
    for n in (1, 2, 3):
        history.meal(weeks_before(TARGET, n), "lunch", yes=10, showed=5, voided=10)
    history.save()
    assert show_rate(app)["show_rate"] == 0.25  # 15 collected of 60 planned-yes


def test_show_rate_uses_only_the_last_8_weeks(app, set_today, history):
    for n in (1, 2, 3):
        history.meal(weeks_before(TARGET, n), "lunch", yes=10, showed=5)
    history.meal(weeks_before(TARGET, 8), "lunch", yes=10, showed=5)    # inside
    history.meal(weeks_before(TARGET, 9), "lunch", yes=100, showed=100)  # outside: ignored
    history.save()
    assert show_rate(app) == {"show_rate": 0.5, "show_rate_source": "historical",
                              "history_samples": 4}


def test_show_rate_only_same_weekday_and_meal(app, set_today, history):
    for n in (1, 2, 3):
        history.meal(weeks_before(TARGET, n), "lunch", yes=10, showed=9)
        history.meal(weeks_before(TARGET, n), "dinner", yes=10, showed=1)               # other meal
        history.meal(weeks_before(TARGET + timedelta(days=1), n), "lunch", yes=10, showed=1)  # Tuesday
    history.save()
    assert show_rate(app, meal_type="lunch")["show_rate"] == 0.9
    assert show_rate(app, meal_type="dinner")["show_rate"] == 0.1
    assert show_rate(app, meal_date=TARGET + timedelta(days=1))["show_rate"] == 0.1


def test_show_rate_falls_back_with_too_little_history(app, set_today, history):
    history.meal(weeks_before(TARGET, 1), "lunch", yes=10, showed=10)
    history.meal(weeks_before(TARGET, 2), "lunch", yes=10, showed=10)
    history.save()
    assert show_rate(app) == {"show_rate": 0.85, "show_rate_source": "default_fallback",
                              "history_samples": 2}


def test_show_rate_falls_back_with_no_history(app, set_today):
    assert show_rate(app) == {"show_rate": 0.85, "show_rate_source": "default_fallback",
                              "history_samples": 0}


def test_show_rate_skips_weeks_with_zero_planned_or_not_served(app, set_today, history):
    """A week with no planned-YES (denominator 0) or with no collections at all (meal not
    served) is not a sample, so two real weeks + these is still too little history."""
    history.meal(weeks_before(TARGET, 1), "lunch", yes=10, showed=10)
    history.meal(weeks_before(TARGET, 2), "lunch", yes=10, showed=10)
    history.meal(weeks_before(TARGET, 3), "lunch", walk_ins=30)        # nobody planned
    history.meal(weeks_before(TARGET, 4), "lunch", yes=10, showed=0)   # not served
    history.save()
    result = show_rate(app)
    assert result["show_rate_source"] == "default_fallback"
    assert result["history_samples"] == 2


def test_show_rate_in_demo_database_is_labelled(app, set_today, history):
    with app.app_context():
        db = get_db()
        db.execute("UPDATE dataset_info SET dataset_kind = 'demo'")
        db.commit()
    for n in (1, 2, 3):
        history.meal(weeks_before(TARGET, n), "lunch", yes=10, showed=8)
    history.save()
    assert show_rate(app)["show_rate_source"] == "demo_history"


def test_minimum_samples_comes_from_config(app, set_today, history):
    app.config["MIN_HISTORY_SAMPLES"] = 1
    app.config["DEFAULT_SHOW_RATE"] = 0.5
    history.meal(weeks_before(TARGET, 1), "lunch", yes=10, showed=7)
    history.save()
    assert show_rate(app)["show_rate"] == 0.7
    assert show_rate(app, meal_type="dinner")["show_rate"] == 0.5


# --- Baseline ---------------------------------------------------------------------------------

def test_baseline_averages_last_4_weeks_of_all_collections(app, set_today, history):
    for n, count in ((1, 100), (2, 110), (3, 120), (4, 130), (5, 1000)):   # week 5 is outside
        history.meal(weeks_before(TARGET, n), "lunch", yes=count // 2, showed=count // 2,
                     walk_ins=count - count // 2)  # baseline counts everyone who collected
    history.save()
    assert baseline(app) == 115.0


def test_baseline_averages_only_weeks_that_were_served(app, set_today, history):
    history.meal(weeks_before(TARGET, 1), "lunch", walk_ins=100)
    history.meal(weeks_before(TARGET, 3), "lunch", walk_ins=121)
    history.save()
    assert baseline(app) == 110.5


def test_baseline_without_history_is_zero(app, set_today):
    assert baseline(app) == 0.0


# --- Generating forecasts ----------------------------------------------------------------------

def test_generate_forecast_per_meal(app, set_today, history):
    for n in (1, 2, 3):
        history.meal(weeks_before(TARGET, n), "lunch", yes=10, showed=8, walk_ins=20)
    history.meal(TARGET, "lunch", yes=50, no=30, walk_ins=0)   # walk_ins for TARGET don't exist yet
    history.meal(TARGET, "breakfast", yes=20)
    history.save()

    with app.app_context():
        lunch = forecast_service.generate(str(TARGET), "lunch")
        breakfast = forecast_service.generate(str(TARGET), "breakfast")

    assert lunch["planned_yes_count"] == 50
    assert lunch["show_rate"] == 0.8 and lunch["show_rate_source"] == "historical"
    assert lunch["predicted_count"] == 40          # 50 × 0.8, nothing added for walk-ins or NOs
    assert lunch["baseline_count"] == 28.0         # (8 + 20) per past week
    assert lunch["history_samples"] == 3 and lunch["low_confidence"] is False
    assert lunch["model_version"] == "v1" and lunch["dataset_kind"] == "real"

    assert breakfast["planned_yes_count"] == 20
    assert breakfast["show_rate_source"] == "default_fallback"
    assert breakfast["predicted_count"] == 17      # 20 × 0.85
    assert breakfast["low_confidence"] is True


def test_regenerating_before_meal_date_overwrites(app, set_today, history):
    history.meal(TARGET, "lunch", yes=10)
    history.save()
    with app.app_context():
        first = forecast_service.generate(str(TARGET), "lunch")
    history.meal(TARGET, "lunch", yes=10)   # 10 more students plan YES
    history.save()
    with app.app_context():
        second = forecast_service.generate(str(TARGET), "lunch")
        rows = get_db().execute("SELECT COUNT(*) FROM forecasts").fetchone()[0]
    assert (first["planned_yes_count"], second["planned_yes_count"]) == (10, 20)
    assert second["predicted_count"] == 17
    assert rows == 1


# --- Freezing: the service's own check (fake today) -------------------------------------------

def test_service_refuses_meal_date_today_or_earlier(app, set_today):
    set_today(TARGET)
    with app.app_context():
        with pytest.raises(ForecastFrozenError):
            forecast_service.generate(str(TARGET), "lunch")


def test_api_generate_single_frozen_date(client, staff, set_today):
    set_today(TARGET)
    response = client.post("/api/forecast/generate", json={"date": str(TARGET)})
    assert response.status_code == 409
    assert error_code(response) == "forecast_frozen"


def test_api_generate_week_skips_frozen_days(client, staff, set_today):
    set_today(TARGET + timedelta(days=2))   # Wednesday: Mon, Tue, Wed are frozen
    response = client.post("/api/forecast/generate", json={"week_start": str(TARGET)})
    assert response.status_code == 200
    assert response.get_json() == {"generated": 12, "skipped_frozen": 9}


def test_frozen_forecast_is_not_overwritten_by_service(app, client, staff, set_today, history):
    history.meal(TARGET, "lunch", yes=10)
    history.save()
    client.post("/api/forecast/generate", json={"date": str(TARGET)})
    before = client.get(f"/api/forecast?date={TARGET}").get_json()

    history.meal(TARGET, "lunch", yes=40)
    history.save()
    set_today(TARGET)   # the meal date has arrived
    assert client.post("/api/forecast/generate", json={"week_start": str(TARGET)}).get_json() == {
        "generated": 18, "skipped_frozen": 3}
    assert client.get(f"/api/forecast?date={TARGET}").get_json() == before


# --- Freezing: the database triggers (real clock) --------------------------------------------

@pytest.fixture
def frozen_forecast(app):
    """A forecast for (real) yesterday, as if it had been generated before that day.

    The insert trigger would refuse to create it now, so the test drops that one trigger,
    inserts the row and puts the identical trigger straight back.
    """
    yesterday = (meal_plan_service.today_ist() - timedelta(days=1)).isoformat()
    with app.app_context():
        db = get_db()
        trigger_sql = db.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'trg_forecasts_insert'").fetchone()[0]
        db.execute("DROP TRIGGER trg_forecasts_insert")
        db.execute(
            "INSERT INTO forecasts (meal_date, meal_type, planned_yes_count, show_rate, "
            "show_rate_source, predicted_count, baseline_count, history_samples) "
            "VALUES (?, 'lunch', 100, 0.9, 'historical', 90, 95.0, 8)", (yesterday,))
        db.execute(trigger_sql)
        db.commit()
    return yesterday


def test_database_blocks_changes_to_frozen_forecast(app, frozen_forecast):
    attempts = [
        ("UPDATE forecasts SET predicted_count = 1 WHERE meal_date = ?", (frozen_forecast,)),
        ("DELETE FROM forecasts WHERE meal_date = ?", (frozen_forecast,)),
        ("INSERT OR REPLACE INTO forecasts (meal_date, meal_type, planned_yes_count, show_rate, "
         "show_rate_source, predicted_count, baseline_count) "
         "VALUES (?, 'lunch', 1, 1, 'historical', 1, 1)", (frozen_forecast,)),
    ]
    with app.app_context():
        db = get_db()
        for sql, params in attempts:
            with pytest.raises(sqlite3.IntegrityError, match="forecast_frozen"):
                db.execute(sql, params)
            db.rollback()
        assert db.execute("SELECT predicted_count FROM forecasts").fetchone()[0] == 90


def test_database_blocks_service_even_if_its_check_is_bypassed(app, frozen_forecast):
    """Pretend the service thinks it is the year 2000: the trigger still refuses."""
    with app.app_context():
        with pytest.raises(ForecastFrozenError):
            forecast_service.generate(frozen_forecast, "lunch", today=date(2000, 1, 1))
        assert get_db().execute("SELECT predicted_count FROM forecasts").fetchone()[0] == 90


def test_api_cannot_regenerate_frozen_forecast(client, staff, frozen_forecast):
    response = client.post("/api/forecast/generate", json={"date": frozen_forecast})
    assert response.status_code == 409
    assert error_code(response) == "forecast_frozen"
    forecast = client.get(f"/api/forecast?date={frozen_forecast}").get_json()["forecasts"][0]
    assert forecast["predicted_count"] == 90


# --- GET /api/forecast ------------------------------------------------------------------------

def test_get_forecasts_by_date_and_week(client, staff, set_today):
    client.post("/api/forecast/generate", json={"week_start": str(TARGET)})

    by_date = client.get(f"/api/forecast?date={TARGET}").get_json()["forecasts"]
    assert [f["meal_type"] for f in by_date] == ["breakfast", "lunch", "dinner"]
    assert set(by_date[0]) == {
        "meal_date", "meal_type", "predicted_count", "baseline_count", "planned_yes_count",
        "show_rate", "show_rate_source", "history_samples", "low_confidence", "dataset_kind",
        "model_version", "generated_at"}

    by_week = client.get(f"/api/forecast?week_start={TARGET}").get_json()["forecasts"]
    assert len(by_week) == 21


@pytest.mark.parametrize("query", ["", f"?date={TARGET}&week_start={TARGET}",
                                   "?date=2030-1-14", "?week_start=2030-01-15"])
def test_get_forecasts_validation(client, staff, query):
    response = client.get(f"/api/forecast{query}")
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


@pytest.mark.parametrize("body", [{}, {"date": "2030-01-14", "week_start": "2030-01-14"},
                                  {"date": "14/01/2030"}, {"week_start": "2030-01-15"}, "x"])
def test_generate_validation(client, staff, body):
    response = client.post("/api/forecast/generate", json=body)
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


# --- GET /api/forecast/plan-summary ----------------------------------------------------------

def test_plan_summary_counts_submitted_plans_only(app, client, staff, history):
    a = history.plan(str(TARGET), "lunch", True)
    history.plan(str(TARGET), "breakfast", True, student_id=a)
    history.plan(str(TARGET), "lunch", False)
    history.plan(str(TARGET + timedelta(days=1)), "dinner", True)   # third student, other day
    history.new_student()                                           # no plan: never counted
    history.save()

    data = client.get(f"/api/forecast/plan-summary?week_start={TARGET}").get_json()
    assert data["week_start"] == str(TARGET)
    assert data["plans_submitted"] == 3
    assert len(data["days"]) == 7
    monday = data["days"][0]["meals"]
    assert monday["lunch"] == {"yes": 1, "no": 1, "no_answer": 1}
    assert monday["breakfast"] == {"yes": 1, "no": 0, "no_answer": 2}
    assert data["days"][1]["meals"]["dinner"] == {"yes": 1, "no": 0, "no_answer": 2}
    for day in data["days"]:
        for counts in day["meals"].values():
            assert counts["yes"] + counts["no"] + counts["no_answer"] == 3


def test_plan_summary_requires_monday(client, staff):
    response = client.get("/api/forecast/plan-summary?week_start=2030-01-15")
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


# --- GET /api/forecast/comparison --------------------------------------------------------------

def add_preparation(app, meal_date, meal_type, prepared, leftover=None):
    with app.app_context():
        db = get_db()
        db.execute("INSERT INTO meal_preparations (meal_date, meal_type, servings_prepared, "
                   "servings_leftover) VALUES (?, ?, ?, ?)", (str(meal_date), meal_type, prepared, leftover))
        db.commit()


def test_comparison(app, client, staff, set_today, history):
    tuesday = TARGET + timedelta(days=1)
    for n in (1, 2, 3, 4):
        history.meal(weeks_before(TARGET, n), "lunch", walk_ins=30)    # baseline 30
    history.meal(TARGET, "lunch", yes=20, showed=18, walk_ins=4)       # actual 22
    history.meal(tuesday, "lunch", yes=10, showed=10)                  # actual 10, no forecast
    history.save()
    client.post("/api/forecast/generate", json={"date": str(TARGET)})  # lunch: 20 × 0.85 = 17
    add_preparation(app, TARGET, "lunch", 30, leftover=6)
    add_preparation(app, tuesday, "lunch", 15)                         # no leftovers recorded

    set_today(TARGET + timedelta(days=7))                              # a week later
    response = client.get(f"/api/forecast/comparison?from={TARGET}&to={TARGET + timedelta(days=30)}")
    assert response.status_code == 200
    data = response.get_json()

    lunches = [m for m in data["meals"] if m["meal_type"] == "lunch"]
    assert lunches[0] == {"meal_date": str(TARGET), "meal_type": "lunch", "actual": 22,
                          "forecast": 17, "baseline": 30.0, "prepared": 30, "leftover": 6,
                          "forecast_error": -5, "baseline_error": 8.0}
    assert lunches[1] == {"meal_date": str(tuesday), "meal_type": "lunch", "actual": 10,
                          "forecast": None, "baseline": None, "prepared": 15, "leftover": None,
                          "forecast_error": None, "baseline_error": None}
    # Breakfast and dinner on TARGET have forecasts (planned 0) and are listed with actual 0.
    assert {m["meal_type"] for m in data["meals"] if m["meal_date"] == str(TARGET)} == {
        "breakfast", "lunch", "dinner"}

    assert data["summary"]["lunch"] == {"forecast_mae": 5.0, "baseline_mae": 8.0, "meals": 2,
                                        "estimated_waste_servings": 11}   # 6 leftover + (15 − 10)
    assert set(data["summary"]) == {"breakfast", "lunch", "dinner"}


def test_comparison_leaves_out_meals_not_yet_over(app, client, staff, set_today):
    client.post("/api/forecast/generate", json={"date": str(TARGET)})
    set_today(TARGET)   # TARGET is today: not over yet
    data = client.get(f"/api/forecast/comparison?from={TARGET}&to={TARGET}").get_json()
    assert data["meals"] == []
    assert data["summary"]["lunch"] == {"forecast_mae": None, "baseline_mae": None, "meals": 0,
                                        "estimated_waste_servings": 0}


@pytest.mark.parametrize("query", ["", "?from=2030-01-01", "?from=2030-01-10&to=2030-01-01",
                                   "?from=2029-01-01&to=2030-01-02", "?from=x&to=y"])
def test_comparison_validation(client, staff, query):
    response = client.get(f"/api/forecast/comparison{query}")
    assert response.status_code == 400
    assert error_code(response) == "validation_error"


# --- Access control ---------------------------------------------------------------------------

ENDPOINTS = [
    ("get", f"/api/forecast/plan-summary?week_start={TARGET}"),
    ("post", "/api/forecast/generate"),
    ("get", f"/api/forecast?date={TARGET}"),
    ("get", f"/api/forecast/comparison?from={TARGET}&to={TARGET}"),
]


@pytest.mark.parametrize("method, path", ENDPOINTS)
def test_forecast_endpoints_need_login(client, method, path):
    assert getattr(client, method)(path, json={}).status_code == 401


@pytest.mark.parametrize("method, path", ENDPOINTS)
def test_students_cannot_use_forecast_endpoints(client, login_as, method, path):
    login_as("student")
    response = getattr(client, method)(path, json={})
    assert response.status_code == 403
    assert error_code(response) == "forbidden"


def test_managers_can_use_forecast_endpoints(client, login_as):
    login_as("manager")
    assert client.get(f"/api/forecast?date={TARGET}").status_code == 200
