"""Plan-driven demand forecast. Owner: Dev C. Algorithm in docs/ARCHITECTURE.md §6.

predicted = round(planned_yes * historical_show_rate)
Only students with a submitted plan and will_attend = 1 contribute; no walk-in term.

Show-up rate (§6.2), over the previous FORECAST_LOOKBACK_WEEKS same-weekday, same-meal dates
that are already over:
    show_rate = (planned-YES students who collected) / (planned-YES students)
Collections by anyone without a YES (no plan, no answer, planned NO) are NOT counted, so
walk-ins can never creep into the forecast. A past date counts as a history sample only if it
had planned-YES students and the meal was served (at least one collection).
With fewer than MIN_HISTORY_SAMPLES samples, DEFAULT_SHOW_RATE is used and labelled
'default_fallback'.

Freezing (§6.5): from 00:00 Asia/Kolkata on the meal date a forecast is never generated,
regenerated or deleted. Checked here first, and again by the triggers in schema.sql.
"""
import math
import sqlite3
from datetime import date, timedelta

from flask import current_app

from ..db import get_db
from .baseline_service import baseline_count, collected_count, previous_same_weekdays
from .meal_plan_service import MEAL_TYPES, today_ist

MODEL_VERSION = "v1"


class ForecastFrozenError(Exception):
    """The meal date is today or earlier (Asia/Kolkata), so its forecast is frozen."""


def is_frozen(meal_date: str, today: date = None) -> bool:
    today = today or today_ist()
    return meal_date <= today.isoformat()


def dataset_kind() -> str:
    """'real' or 'demo', from the one-row dataset_info table."""
    return get_db().execute("SELECT dataset_kind FROM dataset_info WHERE id = 1").fetchone()[0]


def planned_count(meal_date: str, meal_type: str) -> int:
    """Students with a submitted plan who said YES to this meal."""
    return get_db().execute(
        "SELECT COUNT(*) FROM v_submitted_plan_items "
        "WHERE meal_date = ? AND meal_type = ? AND will_attend = 1",
        (meal_date, meal_type),
    ).fetchone()[0]


def planned_and_collected(meal_date: str, meal_type: str) -> int:
    """Planned-YES students who actually collected this meal (voided scans don't count)."""
    return get_db().execute(
        """
        SELECT COUNT(*)
          FROM v_submitted_plan_items p
          JOIN meal_collections c
            ON c.student_id = p.student_id
           AND c.meal_date = p.meal_date
           AND c.meal_type = p.meal_type
           AND c.voided_at IS NULL
         WHERE p.meal_date = ? AND p.meal_type = ? AND p.will_attend = 1
        """,
        (meal_date, meal_type),
    ).fetchone()[0]


def show_rate(meal_date: str, meal_type: str, today: date = None) -> dict:
    """Historical share of planned students who actually collected, same meal_type and weekday.

    Returns {"show_rate": float, "show_rate_source": str, "history_samples": int}.
    """
    config = current_app.config
    today = today or today_ist()
    dates = previous_same_weekdays(
        date.fromisoformat(meal_date), config["FORECAST_LOOKBACK_WEEKS"], today
    )

    samples = total_planned = total_showed = 0
    for past_date in dates:
        planned = planned_count(past_date, meal_type)
        if planned == 0 or collected_count(past_date, meal_type) == 0:
            continue  # nobody planned it, or the meal wasn't served: not a usable sample
        samples += 1
        total_planned += planned
        total_showed += planned_and_collected(past_date, meal_type)

    if samples < config["MIN_HISTORY_SAMPLES"] or total_planned == 0:
        return {"show_rate": config["DEFAULT_SHOW_RATE"], "show_rate_source": "default_fallback",
                "history_samples": samples}

    source = "demo_history" if dataset_kind() == "demo" else "historical"
    return {"show_rate": round(total_showed / total_planned, 4), "show_rate_source": source,
            "history_samples": samples}


def predict(planned_yes: int, rate: float) -> int:
    """round(planned_yes × rate), rounding .5 up (Python's round() would round 2.5 down to 2)."""
    return math.floor(planned_yes * rate + 0.5)


def generate(meal_date: str, meal_type: str, today: date = None) -> dict:
    """Compute and upsert one row into `forecasts` (including the baseline). Returns the row.

    Raises ForecastFrozenError if the meal date is today or earlier (Asia/Kolkata).
    """
    today = today or today_ist()
    if is_frozen(meal_date, today):
        raise ForecastFrozenError(meal_date)

    planned = planned_count(meal_date, meal_type)
    rate = show_rate(meal_date, meal_type, today)
    row = {
        "meal_date": meal_date,
        "meal_type": meal_type,
        "planned_yes_count": planned,
        "show_rate": rate["show_rate"],
        "show_rate_source": rate["show_rate_source"],
        "predicted_count": predict(planned, rate["show_rate"]),
        "baseline_count": baseline_count(meal_date, meal_type, today),
        "history_samples": rate["history_samples"],
        "model_version": MODEL_VERSION,
    }

    db = get_db()
    try:
        # Upsert: insert, or overwrite the earlier forecast for this meal. (Not INSERT OR REPLACE,
        # which deletes the old row first.) The triggers reject this if the meal is frozen.
        db.execute(
            """
            INSERT INTO forecasts (meal_date, meal_type, planned_yes_count, show_rate,
                                   show_rate_source, predicted_count, baseline_count,
                                   history_samples, model_version)
            VALUES (:meal_date, :meal_type, :planned_yes_count, :show_rate, :show_rate_source,
                    :predicted_count, :baseline_count, :history_samples, :model_version)
            ON CONFLICT (meal_date, meal_type) DO UPDATE SET
                planned_yes_count = excluded.planned_yes_count,
                show_rate         = excluded.show_rate,
                show_rate_source  = excluded.show_rate_source,
                predicted_count   = excluded.predicted_count,
                baseline_count    = excluded.baseline_count,
                history_samples   = excluded.history_samples,
                model_version     = excluded.model_version,
                generated_at      = datetime('now', '+5 hours', '+30 minutes')
            """,
            row,
        )
        db.commit()
    except sqlite3.IntegrityError as exc:
        db.rollback()
        if "forecast_frozen" in str(exc):  # e.g. midnight passed between the check and the write
            raise ForecastFrozenError(meal_date)
        raise
    return get_forecasts(meal_date, meal_date, meal_type)[0]


def generate_many(dates: list, today: date = None) -> dict:
    """Generate breakfast, lunch and dinner for each date, skipping frozen meals.
    Returns the API.md counts: {"generated": n, "skipped_frozen": m}."""
    today = today or today_ist()
    generated = skipped = 0
    for meal_date in dates:
        for meal_type in MEAL_TYPES:
            try:
                generate(meal_date, meal_type, today)
                generated += 1
            except ForecastFrozenError:
                skipped += 1
    return {"generated": generated, "skipped_frozen": skipped}


def get_forecasts(date_from: str, date_to: str, meal_type: str = None) -> list:
    """Stored forecasts with meal_date between date_from and date_to, in the API.md shape."""
    kind = dataset_kind()
    rows = get_db().execute(
        "SELECT meal_date, meal_type, predicted_count, baseline_count, planned_yes_count, "
        "show_rate, show_rate_source, history_samples, model_version, generated_at "
        "FROM forecasts "
        "WHERE meal_date BETWEEN ? AND ? AND (? IS NULL OR meal_type = ?) "
        "ORDER BY meal_date, CASE meal_type WHEN 'breakfast' THEN 1 WHEN 'lunch' THEN 2 ELSE 3 END",
        (date_from, date_to, meal_type, meal_type),
    ).fetchall()

    forecasts = []
    for r in rows:
        f = dict(r)
        f["low_confidence"] = r["show_rate_source"] != "historical"
        f["dataset_kind"] = kind
        forecasts.append(f)
    return forecasts


def week_dates(week_start: str) -> list:
    monday = date.fromisoformat(week_start)
    return [(monday + timedelta(days=d)).isoformat() for d in range(7)]


def plan_summary(week_start: str) -> dict:
    """Yes / no / no-answer counts per date and meal, among submitted plans for the week only."""
    db = get_db()
    plans_submitted = db.execute(
        "SELECT COUNT(*) FROM meal_plans WHERE week_start = ? AND status = 'submitted'",
        (week_start,),
    ).fetchone()[0]

    counts = {}
    for r in db.execute(
        "SELECT meal_date, meal_type, SUM(will_attend = 1) AS yes, SUM(will_attend = 0) AS no "
        "FROM v_submitted_plan_items WHERE week_start = ? GROUP BY meal_date, meal_type",
        (week_start,),
    ):
        counts[(r["meal_date"], r["meal_type"])] = (r["yes"], r["no"])

    days = []
    for meal_date in week_dates(week_start):
        meals = {}
        for meal_type in MEAL_TYPES:
            yes, no = counts.get((meal_date, meal_type), (0, 0))
            meals[meal_type] = {"yes": yes, "no": no, "no_answer": plans_submitted - yes - no}
        days.append({"meal_date": meal_date, "meals": meals})
    return {"week_start": week_start, "plans_submitted": plans_submitted, "days": days}
