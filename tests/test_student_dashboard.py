"""Student dashboard page checks."""
def test_student_dashboard_contains_personal_qr_controls(client):
    response = client.get("/student")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'id="student-qr-image"' in html
    assert 'id="qr-download"' in html
    assert 'id="qr-regenerate"' in html
    assert "/api/student/qr.png" in html
