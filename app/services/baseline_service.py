"""Historical-count baseline and the forecast-vs-baseline comparison. Owner: Dev C.
See docs/ARCHITECTURE.md §6.3 and §6.4.

The baseline is what a canteen would cook without NEURALNEXUS: the average number of meals
actually collected on the same weekday and meal over the last few weeks.
"""
from datetime import date, timedelta

from flask import current_app

from ..db import get_db
from .meal_plan_service import MEAL_TYPES, today_ist


def previous_same_weekdays(meal_date: date, count: int, today: date) -> list[str]:
    """The `count` most recent dates with the same weekday as meal_date that are already over
    (before today, Asia/Kolkata) and before meal_date. Newest first, as 'YYYY-MM-DD'.

    Example: meal_date Mon 2026-12-14, today Sat 2026-12-05, count 4
             -> ['2026-11-30', '2026-11-23', '2026-11-16', '2026-11-09']
    (Mon 2026-12-07 is skipped because it hasn't happened yet.)
    """
    latest = meal_date - timedelta(days=7)
    while latest >= today:
        latest -= timedelta(days=7)
    return [(latest - timedelta(weeks=i)).isoformat() for i in range(count)]


def collected_count(meal_date: str, meal_type: str) -> int:
    """Meals actually collected (voided scans don't count)."""
    row = get_db().execute(
        "SELECT collected_count FROM v_daily_collection_counts WHERE meal_date = ? AND meal_type = ?",
        (meal_date, meal_type),
    ).fetchone()
    return row["collected_count"] if row else 0


def baseline_count(meal_date: str, meal_type: str, today: date = None) -> float:
    """Mean collections for the same meal_type and weekday over the last BASELINE_LOOKBACK_WEEKS weeks.

    Only weeks where the meal was actually served (at least one collection) are averaged, so a
    holiday or the weeks before the system was in use don't drag the average to zero.
    Returns 0.0 when there is no history at all.
    """
    today = today or today_ist()
    weeks = current_app.config["BASELINE_LOOKBACK_WEEKS"]
    dates = previous_same_weekdays(date.fromisoformat(meal_date), weeks, today)

    counts = [collected_count(d, meal_type) for d in dates]
    served = [c for c in counts if c > 0]
    if not served:
        return 0.0
    return round(sum(served) / len(served), 2)


def compare(date_from: str, date_to: str, today: date = None) -> dict:
    """Per-meal actual vs forecast vs baseline, with MAE for each method and estimated waste.

    Lists every meal in the range that is already over (before today) and has a forecast, a
    preparation record or any collection. Missing values are None (null in JSON).
    The forecast and baseline come from the stored (frozen) forecast row, so they are exactly
    what the canteen saw before the meal.
    """
    today = today or today_ist()
    last_day = min(date.fromisoformat(date_to), today - timedelta(days=1)).isoformat()
    db = get_db()

    rows = db.execute(
        """
        WITH meals AS (
            SELECT meal_date, meal_type FROM forecasts
            UNION SELECT meal_date, meal_type FROM meal_preparations
            UNION SELECT meal_date, meal_type FROM v_daily_collection_counts
        )
        SELECT m.meal_date, m.meal_type,
               COALESCE(c.collected_count, 0) AS actual,
               f.predicted_count AS forecast,
               f.baseline_count  AS baseline,
               p.servings_prepared AS prepared,
               p.servings_leftover AS leftover
          FROM meals m
          LEFT JOIN v_daily_collection_counts c
                 ON c.meal_date = m.meal_date AND c.meal_type = m.meal_type
          LEFT JOIN forecasts f
                 ON f.meal_date = m.meal_date AND f.meal_type = m.meal_type
          LEFT JOIN meal_preparations p
                 ON p.meal_date = m.meal_date AND p.meal_type = m.meal_type
         WHERE m.meal_date BETWEEN ? AND ?
         ORDER BY m.meal_date,
                  CASE m.meal_type WHEN 'breakfast' THEN 1 WHEN 'lunch' THEN 2 ELSE 3 END
        """,
        (date_from, last_day),
    ).fetchall()

    meals = []
    for r in rows:
        meal = dict(r)
        meal["forecast_error"] = None if r["forecast"] is None else r["forecast"] - r["actual"]
        meal["baseline_error"] = (
            None if r["baseline"] is None else round(r["baseline"] - r["actual"], 2)
        )
        meals.append(meal)

    summary = {meal_type: _summarise([m for m in meals if m["meal_type"] == meal_type])
               for meal_type in MEAL_TYPES}
    return {"meals": meals, "summary": summary}


def _summarise(meals: list) -> dict:
    """MAE per method and estimated waste for one meal type."""
    forecast_errors = [abs(m["forecast_error"]) for m in meals if m["forecast_error"] is not None]
    baseline_errors = [abs(m["baseline_error"]) for m in meals if m["baseline_error"] is not None]

    waste = 0
    for m in meals:
        if m["leftover"] is not None:          # recorded leftovers are the best evidence
            waste += m["leftover"]
        elif m["prepared"] is not None:        # otherwise prepared minus collected
            waste += max(m["prepared"] - m["actual"], 0)

    return {
        "forecast_mae": _mean(forecast_errors),
        "baseline_mae": _mean(baseline_errors),
        "meals": len(meals),
        "estimated_waste_servings": waste,
    }


def _mean(values: list):
    return round(sum(values) / len(values), 2) if values else None
