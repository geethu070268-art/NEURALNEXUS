"""Student QR endpoint tests. See docs/API.md §2."""
from app.db import get_db
from app.services.qr_service import resolve_token


QR = "/api/student/qr"
QR_PNG = "/api/student/qr.png"
QR_REGENERATE = "/api/student/qr/regenerate"


def test_qr_endpoints_require_student_login(client):
    assert client.get(QR).status_code == 401
    assert client.get(QR_PNG).status_code == 401
    assert client.post(QR_REGENERATE).status_code == 401


def test_student_can_fetch_own_qr_metadata_and_png(client, app, login_as):
    student_id = login_as("student")
    metadata = client.get(QR)
    assert metadata.status_code == 200
    body = metadata.get_json()
    assert body["token_id"] > 0
    assert body["image_url"] == QR_PNG
    assert "token" not in body

    png = client.get(QR_PNG)
    assert png.status_code == 200
    assert png.mimetype == "image/png"
    assert png.data.startswith(b"\x89PNG\r\n\x1a\n")

    with app.app_context():
        active = get_db().execute(
            "SELECT token FROM qr_tokens WHERE student_id = ? AND revoked_at IS NULL",
            (student_id,),
        ).fetchone()
        assert active is not None


def test_regenerate_qr_revokes_old_token_and_returns_new_image(client, app, login_as):
    student_id = login_as("student")
    with app.app_context():
        old_token = get_db().execute(
            "SELECT token FROM qr_tokens WHERE student_id = ? AND revoked_at IS NULL",
            (student_id,),
        ).fetchone()["token"]

    response = client.post(QR_REGENERATE)
    assert response.status_code == 201
    assert response.get_json()["image_url"] == QR_PNG

    with app.app_context():
        assert resolve_token(old_token) is None
        active = get_db().execute(
            "SELECT token FROM qr_tokens WHERE student_id = ? AND revoked_at IS NULL",
            (student_id,),
        ).fetchall()
        assert len(active) == 1
        assert active[0]["token"] != old_token
