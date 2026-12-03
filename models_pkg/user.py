"""models_pkg/user.py — User account model."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import validates
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db

VALID_ROLES: frozenset = frozenset({"student", "teacher", "admin"})


class User(db.Model):
    """A registered user account.

    GitHub OAuth was removed; migration 8e4a1c7d2f90 drops the legacy
    ``users.github_id`` column from existing databases.
    """

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(254), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=True)
    role = db.Column(db.String(20), nullable=False, default="student")
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    login_attempts = db.Column(db.Integer, default=0, nullable=False)
    locked_until = db.Column(db.DateTime(timezone=True), nullable=True)

    audit_logs = db.relationship("AuditLog", backref="user", lazy="dynamic")

    @validates("role")
    def _validate_role(self, _key: str, value: str) -> str:
        """Guard against a role outside VALID_ROLES reaching the DB or to_dict()."""
        if value not in VALID_ROLES:
            msg = f"invalid role {value!r}; expected one of {sorted(VALID_ROLES)}"
            raise ValueError(msg)
        return value

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        if not self.password_hash:
            return False
        return check_password_hash(self.password_hash, password)

    def is_locked(self) -> bool:
        if self.locked_until is None:
            return False
        if self.locked_until.tzinfo is None:
            self.locked_until = self.locked_until.replace(tzinfo=UTC)
        return datetime.now(UTC) < self.locked_until

    def increment_login_attempts(self) -> None:
        self.login_attempts = (self.login_attempts or 0) + 1

    def reset_login_attempts(self) -> None:
        self.login_attempts = 0
        self.locked_until = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "email": self.email,
            "role": self.role,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
