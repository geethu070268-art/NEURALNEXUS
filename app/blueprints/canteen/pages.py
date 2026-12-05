"""Flask pages for the canteen staff portal."""
from flask import Blueprint, redirect, render_template, session, url_for

from ...auth_utils import current_user
from ...services.meal_plan_service import today_ist

bp = Blueprint("canteen_pages", __name__)


def _staff_for_page():
    """Return the active staff user, or None when a page should ask for login."""
    if session.get("role") != "staff":
        return None
    user = current_user()
    if user is None or not user["is_active"]:
        session.clear()
        return None
    return user


@bp.get("/canteen/login")
def login_page():
    user = _staff_for_page()
    if user is not None:
        return redirect(url_for("canteen_pages.dashboard_page"))
    return render_template("canteen/login.html")


@bp.get("/canteen")
@bp.get("/canteen/dashboard")
def dashboard_page():
    user = _staff_for_page()
    if user is None:
        return redirect(url_for("canteen_pages.login_page"))
    return render_template(
        "canteen/dashboard.html",
        staff_name=user["full_name"],
        today=today_ist().isoformat(),
    )


@bp.get("/canteen/scan")
def scanner_page():
    user = _staff_for_page()
    if user is None:
        return redirect(url_for("canteen_pages.login_page"))
    return render_template(
        "canteen/scanner.html",
        staff_name=user["full_name"],
        today=today_ist().isoformat(),
    )


@bp.get("/canteen/preparations")
def preparations_page():
    user = _staff_for_page()
    if user is None:
        return redirect(url_for("canteen_pages.login_page"))
    return render_template(
        "canteen/preparations.html",
        staff_name=user["full_name"],
        today=today_ist().isoformat(),
    )
