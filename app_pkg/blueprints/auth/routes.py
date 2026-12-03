"""app_pkg/blueprints/auth/routes.py — Authentication blueprint.

Endpoints (all prefixed /api/v1/auth):
  POST /register  — create a new student account
  POST /login     — exchange credentials for JWT tokens
  POST /logout    — clear the refresh cookie
  GET  /me        — return the current user's profile
  POST /refresh   — issue a new access token using the refresh cookie
"""

from __future__ import annotations

import os
import re
import secrets
from datetime import UTC, datetime, timedelta

from flask import Blueprint, current_app, jsonify, make_response, request
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    decode_token,
    get_jwt,
    get_jwt_identity,
    jwt_required,
    set_refresh_cookies,
    unset_jwt_cookies,
    verify_jwt_in_request,
)
from flask_jwt_extended.exceptions import JWTExtendedException
from jwt.exceptions import PyJWTError
from werkzeug.security import check_password_hash, generate_password_hash

from app_pkg.extensions import csrf, jwt_blacklist_add, jwt_blacklist_check, limiter
from app_pkg.utils import coerce_jwt_identity
from models_pkg import User, db

auth_bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")

_EMAIL_RE = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")

# Burned against unknown emails so a missing account costs the same time as a
# wrong password, closing the user-enumeration timing oracle in POST /login.
_DUMMY_PASSWORD_HASH = generate_password_hash(secrets.token_urlsafe(32))


def _validate_email(email: str) -> str | None:
    if not email or len(email) > 254:  # noqa: PLR2004
        return "Email must be between 1 and 254 characters."
    if not _EMAIL_RE.match(email):
        return "Email address is not valid."
    return None


def _validate_password(password: str) -> str | None:
    if not password or len(password) < 8:  # noqa: PLR2004
        return "Password must be at least 8 characters."
    if len(password) > 128:  # noqa: PLR2004
        return "Password must be at most 128 characters."
    has_digit = any(c.isdigit() for c in password)
    has_special = any(not c.isalnum() for c in password)
    if not (has_digit or has_special):
        return "Password must contain at least one digit or special character."
    return None


def _make_tokens(user: User) -> tuple[str, str]:
    # No PII in the access token: /me reads role and email from the database.
    access_token = create_access_token(identity=str(user.id))
    refresh_token = create_refresh_token(identity=str(user.id))
    return access_token, refresh_token


def _refresh_cookie_name() -> str:
    return current_app.config.get("JWT_REFRESH_COOKIE_NAME", "refresh_token_cookie")


def _refresh_csrf_cookie_name() -> str:
    return current_app.config.get("JWT_REFRESH_CSRF_COOKIE_NAME", "csrf_refresh_token")


def _read_refresh_token() -> str | None:
    return request.cookies.get(_refresh_cookie_name())


def _refresh_csrf_ok() -> bool:
    """Double-submit check for the cookie-backed refresh token.

    The refresh cookie is sent automatically, so a cross-site form post would
    otherwise rotate tokens without reading the response. The CSRF cookie is
    readable only by same-origin JavaScript; comparing it to the header proves
    the request came from our frontend.
    """
    cookie = request.cookies.get(_refresh_csrf_cookie_name(), "")
    header = request.headers.get("X-CSRF-TOKEN") or request.headers.get("X-CSRFToken") or ""
    return bool(cookie) and secrets.compare_digest(cookie, header)


def _revoke_refresh_cookie() -> None:
    """Blacklist the refresh JWT carried in the cookie, if any."""
    token = _read_refresh_token()
    if not token:
        return
    try:
        decoded = decode_token(token)
    except (JWTExtendedException, PyJWTError):
        return
    jti = decoded.get("jti", "")
    if jti:
        jwt_blacklist_add(jti, expires_at=decoded.get("exp"))


@auth_bp.route("/register", methods=["POST"])
@limiter.limit("5 per minute; 20 per day")
def register():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")

    email_err = _validate_email(email)
    if email_err:
        return jsonify({"ok": False, "error": email_err}), 400

    pw_err = _validate_password(password)
    if pw_err:
        return jsonify({"ok": False, "error": pw_err}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({"ok": False, "error": "An account with that email already exists."}), 409

    user = User(email=email, role="student")
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    access_token, refresh_token = _make_tokens(user)
    response = make_response(
        jsonify({"ok": True, "user": user.to_dict(), "access_token": access_token}),
        201,
    )
    set_refresh_cookies(response, refresh_token)
    return response


@auth_bp.route("/login", methods=["POST"])
@limiter.limit("10 per minute; 50 per day")
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "")

    if not email or not password:
        return jsonify({"ok": False, "error": "Email and password are required."}), 400

    user = User.query.filter_by(email=email, is_active=True).first()

    # Account lockout check
    if user and user.is_locked():
        return jsonify({"ok": False, "error": "Account is temporarily locked due to too many failed login attempts. Try again later."}), 423  # noqa: E501

    # Hash comparison runs for both branches so response time does not reveal
    # whether the email exists.
    password_ok = (
        check_password_hash(_DUMMY_PASSWORD_HASH, password)
        if user is None
        else user.check_password(password)
    )
    if not password_ok:
        # Increment failed attempts if user exists
        if user:
            user.increment_login_attempts()
            max_attempts = int(os.environ.get("MAX_LOGIN_ATTEMPTS", "5"))
            if user.login_attempts >= max_attempts:
                lockout_minutes = int(os.environ.get("ACCOUNT_LOCKOUT_MINUTES", "15"))
                user.locked_until = datetime.now(UTC) + timedelta(minutes=lockout_minutes)
                current_app.logger.warning(
                    "Account locked due to failed logins",
                    extra={"email": email, "attempts": user.login_attempts},
                )
            db.session.commit()
        return jsonify({"ok": False, "error": "Invalid email or password."}), 401

    # Successful login — reset attempts
    user.reset_login_attempts()
    db.session.commit()

    access_token, refresh_token = _make_tokens(user)
    response = make_response(
        jsonify({"ok": True, "user": user.to_dict(), "access_token": access_token}),
        200,
    )
    set_refresh_cookies(response, refresh_token)
    return response


@auth_bp.route("/logout", methods=["POST"])
@csrf.exempt
def logout():
    """Log out idempotently, even when the access token already expired.

    Requiring a valid access token here meant an expired session could not
    clear its refresh cookie, so the next page load logged the user back in.
    """
    access_jti = ""
    access_exp = None
    try:
        verify_jwt_in_request(optional=True)
        if get_jwt_identity() is not None:
            jwt_payload = get_jwt()
            access_jti = jwt_payload.get("jti", "")
            access_exp = jwt_payload.get("exp")
    except Exception:  # noqa: BLE001, S110 - expired token must not block logout
        pass
    if access_jti:
        jwt_blacklist_add(access_jti, expires_at=access_exp)
    _revoke_refresh_cookie()

    response = make_response(jsonify({"ok": True, "message": "Logged out successfully."}), 200)
    unset_jwt_cookies(response)
    return response


@auth_bp.route("/me", methods=["GET"])
@jwt_required()
@limiter.limit("30 per minute; 500 per day")
def me():
    user_id = coerce_jwt_identity(get_jwt_identity())
    if user_id is None:
        return jsonify({"ok": False, "error": "Invalid authentication token."}), 401
    user = db.session.get(User, user_id)
    if not user or not user.is_active:
        return jsonify({"ok": False, "error": "User not found or inactive."}), 404
    return jsonify({"ok": True, "user": user.to_dict()}), 200


@auth_bp.route("/refresh", methods=["POST"])
@csrf.exempt
@limiter.limit("20 per minute; 200 per day")
def refresh():  # noqa: PLR0911 - each branch is a distinct token failure
    """Rotate the refresh cookie into a new access token.

    JWT_TOKEN_LOCATION stays headers-only so an access-token cookie can never
    ambiently authenticate a request. The refresh token is read explicitly from
    its own cookie — the only place it is issued — and guarded by the
    double-submit CSRF cookie that set_refresh_cookies() also sets.
    """
    token = _read_refresh_token()
    if not token:
        return jsonify({"ok": False, "error": "Missing refresh token."}), 401
    if not _refresh_csrf_ok():
        return jsonify({"ok": False, "error": "Missing or invalid CSRF token."}), 401
    try:
        decoded = decode_token(token)
    except (JWTExtendedException, PyJWTError):
        return jsonify({"ok": False, "error": "Invalid or expired refresh token."}), 401
    if decoded.get("type") != "refresh":
        return jsonify({"ok": False, "error": "Invalid token type."}), 401

    old_jti = decoded.get("jti", "")
    if old_jti and jwt_blacklist_check(old_jti):
        return jsonify({"ok": False, "error": "Refresh token has been revoked."}), 401

    user_id = coerce_jwt_identity(decoded.get("sub"))
    if user_id is None:
        return jsonify({"ok": False, "error": "Invalid authentication token."}), 401
    user = db.session.get(User, user_id)
    if not user or not user.is_active:
        return jsonify({"ok": False, "error": "User not found or inactive."}), 404

    # Blacklist the old refresh token so it cannot be reused after rotation.
    if old_jti:
        jwt_blacklist_add(old_jti, expires_at=decoded.get("exp"))
    access_token, refresh_token = _make_tokens(user)
    response = make_response(jsonify({"ok": True, "access_token": access_token}), 200)
    set_refresh_cookies(response, refresh_token)
    return response
