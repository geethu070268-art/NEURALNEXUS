"""QR token issue/resolve and PNG rendering.

The QR encodes ONLY an opaque random token, never the student id or personal details.
"""
import io
import secrets

import qrcode

from ..db import get_db


def issue_token(student_id: int) -> str:
    """Revoke any active token for the student and create a new one.

    Does NOT commit: the caller decides the transaction.
    """
    db = get_db()
    db.execute(
        "UPDATE qr_tokens SET revoked_at = datetime('now', '+5 hours', '+30 minutes') "
        "WHERE student_id = ? AND revoked_at IS NULL",
        (student_id,),
    )
    token = secrets.token_urlsafe(24)
    db.execute("INSERT INTO qr_tokens (student_id, token) VALUES (?, ?)", (student_id, token))
    return token


def resolve_token(token: str):
    """Return active token metadata and student, or None if revoked/unknown."""
    return get_db().execute(
        """
        SELECT q.id AS qr_token_id, s.id, s.usn, s.full_name, s.is_active
          FROM qr_tokens q
          JOIN students s ON s.id = q.student_id
         WHERE q.token = ? AND q.revoked_at IS NULL
        """,
        (token,),
    ).fetchone()


def render_png(token: str) -> bytes:
    """Render an opaque student token as a PNG QR code."""
    image = qrcode.make(token)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()
