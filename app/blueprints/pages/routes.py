"""HTML page routes for the student portal. Owner: Dev A."""
from flask import Blueprint, redirect, render_template, url_for

bp = Blueprint("pages", __name__)


@bp.get("/")
def index():
    return redirect(url_for("pages.student_login"))


@bp.get("/register")
def student_register():
    return render_template("student/register.html")


@bp.get("/login")
def student_login():
    return render_template("student/login.html")


@bp.get("/student")
def student_dashboard():
    return render_template("student/dashboard.html")
