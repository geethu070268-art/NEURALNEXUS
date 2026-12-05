"""/api/student — profile, weekly meal plans, QR, own history. Owner: Dev A. See docs/API.md §2."""
from datetime import date, timedelta

from flask import Blueprint, request, make_response

from ...auth_utils import current_user, login_required
from ...errors import api_error
from ...services import auth_service
from ...services import meal_plan_service
from ...services import qr_service
from ...services.meal_plan_service import MEAL_TYPES, MealPlanError

bp = Blueprint("student", __name__)


@bp.get("/profile")
@login_required("student")
def get_profile():
    from ...db import get_db
    row = get_db().execute("SELECT usn, full_name, email, department, hostel FROM students WHERE id = ?", (current_user()["id"],)).fetchone()
    return dict(row)

@bp.patch("/profile")
@login_required("student")
def update_profile():
    body = request.get_json(silent=True)
    allowed = {"full_name", "department", "hostel", "password"}
    if not isinstance(body, dict) or not body or set(body) - allowed:
        return api_error("validation_error", "Send one or more supported profile fields.", 400)

    fields = {}
    for name in ("full_name", "department", "hostel"):
        if name not in body:
            continue
        value = body[name]
        if value is None and name in ("department", "hostel"):
            fields[name] = None
            continue
        if not isinstance(value, str):
            return api_error("validation_error", f"{name} must be text.", 400)
        value = value.strip()
        if name == "full_name":
            if not value or len(value) > 100:
                return api_error("validation_error", "full_name is required (at most 100 characters).", 400)
        elif len(value) > 50:
            return api_error("validation_error", f"{name} must be at most 50 characters.", 400)
        fields[name] = value or None

    if "password" in body:
        password = body["password"]
        if not isinstance(password, str) or not 8 <= len(password) <= 128:
            return api_error("validation_error", "Password must be 8 to 128 characters.", 400)
        fields["password"] = password

    try:
        profile = auth_service.update_student_profile(current_user()["id"], fields)
    except ValueError as exc:
        return api_error("validation_error", str(exc), 400)
    return profile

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

def _qr_metadata():
    from ...db import get_db
    row = get_db().execute("SELECT id, issued_at FROM qr_tokens WHERE student_id = ? AND revoked_at IS NULL", (current_user()["id"],)).fetchone()
    if row is None:
        return api_error("not_found", "No active QR token is available.", 404)
    return {"token_id": row["id"], "issued_at": row["issued_at"], "image_url": "/api/student/qr.png"}

@bp.get("/qr")
@login_required("student")
def get_qr():
    return _qr_metadata()

@bp.get("/qr.png")
@login_required("student")
def get_qr_png():
    from ...db import get_db
    row = get_db().execute("SELECT token FROM qr_tokens WHERE student_id = ? AND revoked_at IS NULL", (current_user()["id"],)).fetchone()
    if row is None:
        return api_error("not_found", "No active QR token is available.", 404)
    response = make_response(qr_service.render_png(row["token"]))
    response.headers["Content-Type"] = "image/png"
    response.headers["Cache-Control"] = "no-store"
    return response

@bp.post("/qr/regenerate")
@login_required("student")
def regenerate_qr():
    from ...db import get_db
    qr_service.issue_token(current_user()["id"])
    get_db().commit()
    return _qr_metadata(), 201

@bp.get("/collections")
@login_required("student")
def my_collections():
    from ...db import get_db
    start, end = request.args.get("from"), request.args.get("to")
    if start and parse_date(start) is None or end and parse_date(end) is None:
        return api_error("validation_error", "from and to must use YYYY-MM-DD format.", 400)
    sql = "SELECT meal_date, meal_type, collected_at FROM meal_collections WHERE student_id = ? AND voided_at IS NULL"
    params = [current_user()["id"]]
    if start:
        sql += " AND meal_date >= ?"; params.append(start)
    if end:
        sql += " AND meal_date <= ?"; params.append(end)
    sql += " ORDER BY meal_date DESC, collected_at DESC"
    from ...db import get_db
    return {"collections": [dict(r) for r in get_db().execute(sql, params).fetchall()]}
