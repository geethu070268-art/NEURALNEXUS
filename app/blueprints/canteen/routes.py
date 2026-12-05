"""Canteen API routes. Request/response contract: docs/API.md §3."""
from datetime import date, timedelta

from flask import Blueprint, jsonify, request, session

from ...auth_utils import current_user, login_required
from ...errors import api_error
from ...services import canteen_service, forecast_service, meal_window, qr_service
from ...services.meal_plan_service import MEAL_TYPES, today_ist

bp = Blueprint("canteen", __name__)


def _parse_date(value):
    """Parse exactly YYYY-MM-DD, returning a date or None."""
    if not isinstance(value, str):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def _validation_error(message):
    return api_error("validation_error", message, 400)


def _duplicate_collection_error(collected_at):
    response, status = api_error(
        "already_collected", "This student has already collected this meal.", 409
    )
    payload = response.get_json()
    payload["error"]["collected_at"] = collected_at
    return jsonify(payload), status


@bp.post("/scan")
@login_required("staff")
def scan():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _validation_error("Send the QR token and optional meal_type as a JSON object.")

    token = body.get("token")
    if not isinstance(token, str) or not token.strip():
        return _validation_error("token is required and must be a non-empty string.")
    token = token.strip()

    requested_meal = body.get("meal_type")
    if requested_meal is not None and requested_meal not in MEAL_TYPES:
        return _validation_error("meal_type must be breakfast, lunch or dinner.")

    student = qr_service.resolve_token(token)
    if student is None:
        return api_error("invalid_token", "This QR token is invalid or has been revoked.", 404)
    if not student["is_active"]:
        return api_error("account_inactive", "This student account has been deactivated.", 403)

    active_window = meal_window.current_meal()
    if active_window is None:
        return api_error("outside_meal_window", "There is no meal service open right now.", 422)
    meal_date, active_meal = active_window
    if requested_meal is not None and requested_meal != active_meal:
        return api_error(
            "outside_meal_window",
            f"The {requested_meal} collection window is not open right now.",
            422,
        )
    meal_type = requested_meal or active_meal

    try:
        collection = canteen_service.record_collection(
            student=student,
            meal_date=meal_date,
            meal_type=meal_type,
            scanned_by=session["user_id"],
        )
    except canteen_service.AlreadyCollectedError as exc:
        return _duplicate_collection_error(exc.collected_at)

    return {
        "status": "collected",
        "collection_id": collection["id"],
        "student": {"usn": student["usn"], "full_name": student["full_name"]},
        "meal_date": meal_date,
        "meal_type": meal_type,
        "had_planned": collection["had_planned"],
    }, 201


@bp.get("/collections")
@login_required("staff")
def list_collections():
    meal_date = request.args.get("date")
    meal_type = request.args.get("meal_type")
    if _parse_date(meal_date) is None:
        return _validation_error("date is required in YYYY-MM-DD format.")
    if meal_type not in MEAL_TYPES:
        return _validation_error("meal_type is required and must be breakfast, lunch or dinner.")

    return {"collections": canteen_service.list_collections(meal_date, meal_type)}


@bp.get("/collections/summary")
@login_required("staff")
def collections_summary():
    meal_date = request.args.get("date")
    if _parse_date(meal_date) is None:
        return _validation_error("date is required in YYYY-MM-DD format.")

    base_counts = canteen_service.daily_counts(meal_date)
    forecasts = {
        item["meal_type"]: item["predicted_count"]
        for item in forecast_service.get_forecasts(meal_date, meal_date)
    }
    meals = []
    for meal_type in MEAL_TYPES:
        meals.append({
            "meal_type": meal_type,
            "collected": base_counts[meal_type]["collected"],
            "planned_yes": forecast_service.planned_count(meal_date, meal_type),
            "forecast": forecasts.get(meal_type),
            "prepared": base_counts[meal_type]["prepared"],
        })
    return {"date": meal_date, "meals": meals}


@bp.delete("/collections/<int:collection_id>")
@login_required("manager")
def void_collection(collection_id):
    result = canteen_service.void_collection(collection_id, session["user_id"])
    if result is None:
        return api_error("not_found", "Collection not found.", 404)
    return result


@bp.get("/preparations")
@login_required("staff")
def list_preparations():
    date_from = request.args.get("from")
    date_to = request.args.get("to")
    if date_from is not None and _parse_date(date_from) is None:
        return _validation_error("from must be in YYYY-MM-DD format.")
    if date_to is not None and _parse_date(date_to) is None:
        return _validation_error("to must be in YYYY-MM-DD format.")
    if date_from and date_to and date_from > date_to:
        return _validation_error("from must be on or before to.")
    return {"preparations": canteen_service.list_preparations(date_from, date_to)}


@bp.put("/preparations/<meal_date>/<meal_type>")
@login_required("staff")
def upsert_preparation(meal_date, meal_type):
    parsed_date = _parse_date(meal_date)
    if parsed_date is None:
        return _validation_error("meal_date must be in YYYY-MM-DD format.")
    if meal_type not in MEAL_TYPES:
        return _validation_error("meal_type must be breakfast, lunch or dinner.")

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _validation_error("Send preparation details as a JSON object.")

    prepared = body.get("servings_prepared")
    if isinstance(prepared, bool) or not isinstance(prepared, int) or prepared < 0:
        return _validation_error("servings_prepared must be a whole number of zero or more.")

    leftover = body.get("servings_leftover")
    if leftover is not None and (
        isinstance(leftover, bool) or not isinstance(leftover, int) or leftover < 0
    ):
        return _validation_error("servings_leftover must be null or a whole number of zero or more.")

    notes = body.get("menu_notes")
    if notes is not None and not isinstance(notes, str):
        return _validation_error("menu_notes must be a string or null.")

    older_than_two_days = parsed_date < today_ist() - timedelta(days=2)
    user = current_user()
    existing = canteen_service.get_preparation(meal_date, meal_type)
    if older_than_two_days and existing is not None and user["staff_role"] != "manager":
        return api_error("forbidden", "Only a manager can edit preparations older than two days.", 403)

    return canteen_service.upsert_preparation(
        meal_date=meal_date,
        meal_type=meal_type,
        servings_prepared=prepared,
        servings_leftover=leftover,
        menu_notes=notes,
        recorded_by=session["user_id"],
    )
