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
    """Return the student row for an active token, or None."""
    raise NotImplementedError


def render_png(token: str) -> bytes:
    """Render the token as a PNG with the `qrcode` package."""
    raise NotImplementedError
