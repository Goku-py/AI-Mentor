"""models_pkg/audit_log.py — AuditLog model."""

from __future__ import annotations

from datetime import UTC, datetime

from .extensions import db


class AuditLog(db.Model):
    """One row per /api/v1/analyze call.

    Stores the first 200 chars of code only — never the full submission
    (storage efficiency + GDPR hygiene).
    """

    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    language = db.Column(db.String(20), nullable=False)
    had_error = db.Column(db.Boolean, nullable=False, default=False)
    code_snippet = db.Column(db.String(200), nullable=True)
    timestamp = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        index=True,
    )
