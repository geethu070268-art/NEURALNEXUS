"""Smoke tests for the student-facing HTML routes."""
from conftest import DEFAULT_PASSWORD


def test_register_and_login_pages_render(client):
    assert client.get("/register").status_code == 200
    assert client.get("/login").status_code == 200


def test_student_dashboard_requires_student_session(client):
    response = client.get("/student")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_student_dashboard_after_login(client, make_student):
    make_student()
    login = client.post("/api/auth/login", json={
        "role": "student", "identifier": "1AB21CS042", "password": DEFAULT_PASSWORD
    })
    assert login.status_code == 200
    dashboard = client.get("/student")
    assert dashboard.status_code == 200
    assert b"student-name" in dashboard.data


def test_dashboard_rejects_staff_session(client, make_staff):
    make_staff()
    login = client.post("/api/auth/login", json={
        "role": "staff", "identifier": "kitchen1", "password": DEFAULT_PASSWORD
    })
    assert login.status_code == 200
    response = client.get("/student")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
