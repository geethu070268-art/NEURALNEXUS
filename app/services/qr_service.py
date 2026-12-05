"""QR token issue/resolve. Owner: Dev A (issue) with Dev B (resolve). See docs/ARCHITECTURE.md §5.

The QR encodes ONLY an opaque random token (secrets.token_urlsafe(24)), never the student id.
"""
import secrets

from ..db import get_db


def issue_token(student_id: int) -> str:
    """Revoke any active token for the student and create a new one.

    Does NOT commit: the caller decides the transaction (registration commits the new
    student and their first token together).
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
    """Return token metadata and its student, even if inactive, or None if revoked/unknown.

    The caller uses ``is_active`` to distinguish a deactivated student (403) from an invalid
    or revoked token (404). Never expose the token in the returned student data.
    """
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
    """Render the token as a PNG with the `qrcode` package."""
    import io
    import qrcode

    image = qrcode.make(token)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()
