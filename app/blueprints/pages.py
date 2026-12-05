"""HTML page routes for the student portal."""
from datetime import timedelta
from flask import Blueprint, redirect, render_template, session
from ..auth_utils import current_user
from .student.routes import meal_plan_service

bp = Blueprint("pages", __name__)


@bp.get("/")
def home():
    return redirect("/login")


@bp.get("/register")
def student_register():
    return render_template("student/register.html")


@bp.get("/login")
def student_login():
    return render_template("student/login.html")


@bp.get("/student")
def student_dashboard():
    user = current_user()
    if user is None or not user["is_active"] or session.get("role") != "student":
        return redirect("/login")
    return render_template("student/dashboard.html")

def _student_page(template, **context):
    user = current_user()
    if user is None or not user["is_active"] or session.get("role") != "student":
        return redirect("/login")
    return render_template(template, **context)

@bp.get("/student/qr")
def student_qr():
    return _student_page("student/qr.html")

@bp.get("/student/plan")
def student_plan():
    today = meal_plan_service.today_ist()
    monday = today - timedelta(days=today.weekday()) + timedelta(days=7)
    return _student_page("student/meal_plan.html", week_start=monday.isoformat())
