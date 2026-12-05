"""/api/student — profile, weekly meal plans, QR, own history. Owner: Dev A. See docs/API.md §2."""
from datetime import date, timedelta

from flask import Blueprint, Response, request

from ...auth_utils import current_user, login_required
from ...db import get_db
from ...errors import api_error
from ...services import meal_plan_service, qr_service
from ...services.meal_plan_service import MEAL_TYPES, MealPlanError

bp = Blueprint("student", __name__)


@bp.get("/profile")
def get_profile(): raise NotImplementedError

@bp.patch("/profile")
def update_profile(): raise NotImplementedError

# --- Weekly meal plans ------------------------------------------------------------------
# The student is always taken from the session, never from the URL or body, so a student can
# only ever read or submit their own plan.


def parse_date(text):
    """'YYYY-MM-DD' -> date, or None if it is not exactly a valid date in that format."""
    if not isinstance(text, str):
        return None
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == text else None


def parse_monday(week_start):
    monday = parse_date(week_start)
    if monday is None or monday.weekday() != 0:
        return None
    return monday


def not_a_monday():
    return api_error("not_a_monday", "week_start must be a Monday in YYYY-MM-DD format.", 400)


def parse_items(body, monday):
    """Validate the POST body. Returns (items, None) or (None, error message)."""
    if not isinstance(body, dict) or not isinstance(body.get("items"), list):
        return None, 'Send {"items": [...]} as a JSON object.'
    if not body["items"]:
        return None, "Choose yes or no for at least one meal."

    week_end = monday + timedelta(days=6)
    items, seen = [], set()
    for item in body["items"]:
        if not isinstance(item, dict):
            return None, "Each item must be an object with meal_date, meal_type and will_attend."
        meal_date = parse_date(item.get("meal_date"))
        meal_type = item.get("meal_type")
        will_attend = item.get("will_attend")
        if meal_date is None or not (monday <= meal_date <= week_end):
            return None, f"meal_date must be a date between {monday} and {week_end}."
        if meal_type not in MEAL_TYPES:
            return None, "meal_type must be breakfast, lunch or dinner."
        if not isinstance(will_attend, bool):
            return None, "will_attend must be true or false."
        key = (meal_date, meal_type)
        if key in seen:
            return None, f"{meal_type} on {meal_date} appears more than once."
        seen.add(key)
        items.append({"meal_date": meal_date.isoformat(), "meal_type": meal_type,
                      "will_attend": will_attend})
    return items, None


@bp.get("/meal-plans/<week_start>")
@login_required("student")
def get_meal_plan(week_start):
    if parse_monday(week_start) is None:
        return not_a_monday()
    return meal_plan_service.get_plan(current_user()["id"], week_start)


@bp.post("/meal-plans/<week_start>")
@login_required("student")
def submit_meal_plan(week_start):  # one-time; no edit/delete routes by design
    monday = parse_monday(week_start)
    if monday is None:
        return not_a_monday()
    if monday <= meal_plan_service.today_ist():
        return api_error("week_already_started",
                         "This week has already started. You can only plan upcoming weeks.", 422)

    items, problem = parse_items(request.get_json(silent=True), monday)
    if problem:
        return api_error("validation_error", problem, 400)

    try:
        plan = meal_plan_service.submit_plan(current_user()["id"], week_start, items)
    except MealPlanError as exc:
        return api_error(exc.code, exc.message, exc.status)
    return plan, 201


def _active_qr_token(student_id):
    return get_db().execute(
        """SELECT id AS token_id, token, issued_at FROM qr_tokens
           WHERE student_id = ? AND revoked_at IS NULL""",
        (student_id,),
    ).fetchone()


def _qr_metadata(token_row):
    return {"token_id": token_row["token_id"], "issued_at": token_row["issued_at"],
            "image_url": "/api/student/qr.png"}


@bp.get("/qr")
@login_required("student")
def get_qr():
    token_row = _active_qr_token(current_user()["id"])
    if token_row is None:
        return api_error("qr_not_found", "No active QR code exists for this account.", 404)
    return _qr_metadata(token_row)


@bp.get("/qr.png")
@login_required("student")
def get_qr_png():
    token_row = _active_qr_token(current_user()["id"])
    if token_row is None:
        return api_error("qr_not_found", "No active QR code exists for this account.", 404)
    return Response(qr_service.render_png(token_row["token"]), mimetype="image/png",
                    headers={"Cache-Control": "no-store"})


@bp.post("/qr/regenerate")
@login_required("student")
def regenerate_qr():
    student_id = current_user()["id"]
    qr_service.issue_token(student_id)
    get_db().commit()
    token_row = _active_qr_token(student_id)
    return _qr_metadata(token_row), 201


@bp.get("/collections")
def my_collections(): raise NotImplementedError
