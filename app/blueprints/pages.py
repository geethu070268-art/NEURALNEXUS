"""HTML page routes for the student portal."""
from flask import Blueprint, redirect, render_template, session
from ..auth_utils import current_user

bp = Blueprint("pages", __name__)


@bp.get("/")
def home():
    return redirect("/login")


@bp.get("/register")
def register_page():
    return render_template("student/register.html")


@bp.get("/login")
def login_page():
    return render_template("student/login.html")


@bp.get("/student")
def student_dashboard():
    user = current_user()
    if user is None or not user.get("is_active") or session.get("role") != "student":
        return redirect("/login")
    return render_template("student/dashboard.html")
