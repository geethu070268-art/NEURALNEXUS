"""/api/forecast — generate and read forecasts, baseline comparison. Owner: Dev C. See docs/API.md §4.

All endpoints are for canteen staff (managers included).
"""
from datetime import date, timedelta

from flask import Blueprint, request

from ...auth_utils import login_required
from ...errors import api_error
from ...services import baseline_service, forecast_service

bp = Blueprint("forecast", __name__)

MAX_COMPARISON_DAYS = 366


def validation_error(message):
    return api_error("validation_error", message, 400)


def parse_date(text):
    """'YYYY-MM-DD' -> date, or None if it is not exactly a valid date in that format."""
    if not isinstance(text, str):
        return None
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == text else None


def parse_monday(text):
    monday = parse_date(text)
    return monday if monday is not None and monday.weekday() == 0 else None


@bp.get("/plan-summary")
@login_required("staff")
def plan_summary():
    week_start = request.args.get("week_start")
    if parse_monday(week_start) is None:
        return validation_error("week_start must be a Monday in YYYY-MM-DD format.")
    return forecast_service.plan_summary(week_start)


@bp.post("/generate")
@login_required("staff")
def generate():
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or ("date" in body) == ("week_start" in body):
        return validation_error('Send exactly one of "date" or "week_start".')

    if "date" in body:
        if parse_date(body["date"]) is None:
            return validation_error("date must be in YYYY-MM-DD format.")
        if forecast_service.is_frozen(body["date"]):
            return api_error("forecast_frozen",
                             "Forecasts are frozen from the start of their meal date.", 409)
        dates = [body["date"]]
    else:
        if parse_monday(body["week_start"]) is None:
            return validation_error("week_start must be a Monday in YYYY-MM-DD format.")
        dates = forecast_service.week_dates(body["week_start"])

    result = forecast_service.generate_many(dates)
    if "date" in body and result["generated"] == 0:
        # Midnight passed between the check above and the write: the database refused.
        return api_error("forecast_frozen",
                         "Forecasts are frozen from the start of their meal date.", 409)
    return result


@bp.get("")
@login_required("staff")
def get_forecasts():
    meal_date = request.args.get("date")
    week_start = request.args.get("week_start")
    if (meal_date is None) == (week_start is None):
        return validation_error("Use exactly one of ?date= or ?week_start=.")

    if meal_date is not None:
        if parse_date(meal_date) is None:
            return validation_error("date must be in YYYY-MM-DD format.")
        return {"forecasts": forecast_service.get_forecasts(meal_date, meal_date)}

    monday = parse_monday(week_start)
    if monday is None:
        return validation_error("week_start must be a Monday in YYYY-MM-DD format.")
    sunday = (monday + timedelta(days=6)).isoformat()
    return {"forecasts": forecast_service.get_forecasts(week_start, sunday)}


@bp.get("/comparison")
@login_required("staff")
def comparison():
    date_from = parse_date(request.args.get("from"))
    date_to = parse_date(request.args.get("to"))
    if date_from is None or date_to is None:
        return validation_error("from and to are required, in YYYY-MM-DD format.")
    if date_from > date_to:
        return validation_error("from must be on or before to.")
    if (date_to - date_from).days >= MAX_COMPARISON_DAYS:
        return validation_error(f"The range can be at most {MAX_COMPARISON_DAYS} days.")
    return baseline_service.compare(date_from.isoformat(), date_to.isoformat())
