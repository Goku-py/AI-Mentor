"""
app_pkg/config.py — Configuration classes for every environment.

Usage in create_app():
    app.config.from_object(DevelopmentConfig)   # dev
    app.config.from_object(ProductionConfig)    # prod
    app.config.from_object(TestingConfig)       # pytest
"""

import os
import re
import secrets
from datetime import timedelta
from typing import ClassVar
from urllib.parse import urlparse

from sqlalchemy.pool import NullPool, StaticPool


def _is_prod() -> bool:
    return (os.environ.get("FLASK_ENV") or os.environ.get("APP_ENV") or "").strip().lower() in {
        "prod",
        "production",
    }


def _normalize_db_url(raw_url: str) -> str:
    """Extract and force the bundled psycopg v3 driver for PostgreSQL URLs."""
    url = raw_url.strip()
    # Accept a pasted shell assignment or `psql '...'` command as well as a
    # bare URL; Render users commonly copy more than the value.
    match = re.search(r"postgres(?:ql)?(?:\+psycopg2)?://\S+", url)
    url = match.group(0).rstrip("'\"`") if match else url.strip("'\"`")
    for prefix in ("postgres://", "postgresql://", "postgresql+psycopg2://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.split("://", 1)[1]
    return url


def _db_engine_options(db_url: str) -> dict:
    """Return sensible SQLAlchemy engine options based on the DB type."""
    if "sqlite" in db_url:
        # SQLite is file-based — no connection pooling needed
        return {"poolclass": NullPool}
    # PostgreSQL / MySQL — use connection pool with health checks
    return {
        "pool_size": int(os.environ.get("DB_POOL_SIZE", "5")),
        "max_overflow": int(os.environ.get("DB_MAX_OVERFLOW", "10")),
        "pool_timeout": 30,
        "pool_recycle": 1800,  # recycle connections every 30 min (prevents stale conn)
        "pool_pre_ping": True,  # test connection before use (prevents "server closed" crashes)
    }


class BaseConfig:
    # Secret key
    SECRET_KEY: str = (os.environ.get("SECRET_KEY") or "").strip() or secrets.token_hex(32)

    # CSRF
    WTF_CSRF_SECRET_KEY: str = (
        os.environ.get("WTF_CSRF_SECRET_KEY") or ""
    ).strip() or secrets.token_hex(32)
    WTF_CSRF_TIME_LIMIT: int = 3600
    WTF_CSRF_HEADERS: ClassVar[list] = ["X-CSRFToken"]

    # JWT
    JWT_SECRET_KEY: str = (os.environ.get("JWT_SECRET_KEY") or "").strip() or secrets.token_hex(32)
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=15)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=30)
    # Headers only: the backend never sets an access-token cookie, so accepting one
    # would let a cookie ambiently authenticate state-changing endpoints (e.g. /analyze).
    JWT_TOKEN_LOCATION: ClassVar[list] = ["headers"]
    JWT_COOKIE_CSRF_PROTECT: bool = True
    JWT_COOKIE_SAMESITE: str = "Lax"

    # Database
    # Neon exposes a pooled DATABASE_URL and a direct DATABASE_URL_UNPOOLED.
    # This app owns its SQLAlchemy pool, so prefer the direct host.
    _unpooled_db_url: str = (os.environ.get("DATABASE_URL_UNPOOLED") or "").strip()
    _raw_db_url: str = (
        _unpooled_db_url
        if "://" in _unpooled_db_url
        else (os.environ.get("DATABASE_URL") or "sqlite:///app.db").strip()
    )
    # requirements.lock ships psycopg v3, not psycopg2. Force the driver so
    # SQLAlchemy 2.0 does not select its psycopg2 dialect by default.
    SQLALCHEMY_DATABASE_URI: str = _normalize_db_url(_raw_db_url)
    if "sqlite" not in _raw_db_url and "sslmode" not in _raw_db_url:
        # Managed Postgres needs TLS; localhost/CI Postgres does not.
        _db_host = (urlparse(SQLALCHEMY_DATABASE_URI).hostname or "").lower()
        if _db_host not in {"localhost", "127.0.0.1", "::1", ""}:
            SQLALCHEMY_DATABASE_URI += (
                "&sslmode=require" if "?" in SQLALCHEMY_DATABASE_URI else "?sslmode=require"
            )
    SQLALCHEMY_TRACK_MODIFICATIONS: bool = False

    # Rate limiting
    RATELIMIT_STORAGE_URI: str = os.environ.get("RATE_LIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED: bool = True

    # ------------------------------------------------------------------
    # Sandbox Docker images (pinned by SHA256 digest for supply-chain security)
    #   Regenerate digests with:
    #     docker buildx imagetools inspect <image>:<tag> --format '{{.Manifest.Digest}}'
    #   Update all digests simultaneously after testing the new images.
    # ------------------------------------------------------------------
    SANDBOX_IMAGES: ClassVar[dict[str, str]] = {
        "python": os.environ.get(
            "SANDBOX_IMAGE_PYTHON",
            "python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34",
        ),
        "gcc": os.environ.get(
            "SANDBOX_IMAGE_GCC",
            "gcc:12@sha256:3d8481d1f6831bdc43e7973c00b6af00298ec2de392f10ae879e652f185e956f",
        ),
        "java": os.environ.get(
            "SANDBOX_IMAGE_JAVA",
            "eclipse-temurin:17-jdk@sha256:0a05b81b23c4695bbf6bfcd057feb642db27709891e77b97eedfd564800b4ffe",
        ),
    }

    # ------------------------------------------------------------------
    # Account lockout (auth hardening)
    # ------------------------------------------------------------------
    MAX_LOGIN_ATTEMPTS: int = int(os.environ.get("MAX_LOGIN_ATTEMPTS", "5"))
    ACCOUNT_LOCKOUT_MINUTES: int = int(os.environ.get("ACCOUNT_LOCKOUT_MINUTES", "15"))

    # ------------------------------------------------------------------
    # JWT token blacklist storage (in-memory for dev, Redis for prod).
    # The enabled/storage decision is resolved once in create_app()'s
    # _init_extensions(), which overwrites both keys on app.config.
    # ------------------------------------------------------------------
    JWT_BLACKLIST_STORAGE_URI: str = os.environ.get(
        "JWT_BLACKLIST_STORAGE_URI", "memory://"
    )

    # ------------------------------------------------------------------
    # Host (non-Docker) code execution. Running untrusted student code as a
    # direct child of the Flask process has no namespace/uid/network isolation,
    # so it is forbidden in Production — Docker sandbox only.
    # analyzer/core.py::_host_execution_allowed() is the consumer to migrate.
    # ------------------------------------------------------------------
    ALLOW_HOST_EXECUTION: bool = os.environ.get("HOST_EXECUTION_ENABLED") == "1"

    # ------------------------------------------------------------------
    # Shared secret required of anonymous /analyze callers (X-API-Key).
    # Read from app.config at request time so it can be overridden in tests.
    # ------------------------------------------------------------------
    ANALYZE_API_KEY: str = (os.environ.get("ANALYZE_API_KEY") or "").strip()


# Set pool options AFTER class definition so _db_engine_options() can be called cleanly
BaseConfig.SQLALCHEMY_ENGINE_OPTIONS = _db_engine_options(BaseConfig._raw_db_url)


class DevelopmentConfig(BaseConfig):
    DEBUG: bool = True
    JWT_COOKIE_SECURE: bool = False
    SESSION_COOKIE_SECURE: bool = False
    SESSION_COOKIE_HTTPONLY: bool = True
    SESSION_COOKIE_SAMESITE: str = "Lax"


class ProductionConfig(BaseConfig):
    DEBUG: bool = False
    MAX_CONTENT_LENGTH: int = 512 * 1024
    # Untrusted code must go through the Docker sandbox in Production.
    ALLOW_HOST_EXECUTION: bool = False
    JWT_COOKIE_SECURE: bool = True
    SESSION_COOKIE_SECURE: bool = True
    SESSION_COOKIE_HTTPONLY: bool = True
    SESSION_COOKIE_SAMESITE: str = "Lax"

    @classmethod
    def validate(cls):
        # Fail-fast in Production if critical secrets are not explicitly provided.
        # Otherwise, the BaseConfig fallback (secrets.token_hex) will silently
        # regenerate keys on every restart, logging all users out instantly.
        if not os.environ.get("SECRET_KEY"):
            msg = "CRITICAL ERROR: SECRET_KEY environment variable MUST be set in Production!"
            raise RuntimeError(msg)
        if not os.environ.get("JWT_SECRET_KEY"):
            msg = "CRITICAL ERROR: JWT_SECRET_KEY environment variable MUST be set in Production!"
            raise RuntimeError(msg)

        _flask_debug = os.environ.get("FLASK_DEBUG", "").strip().lower()
        if _flask_debug and _flask_debug not in {"0", "false", ""}:
            msg = (
                "CRITICAL ERROR: FLASK_DEBUG env var is set to a truthy value in Production. "
                "This enables the Werkzeug debugger, which allows arbitrary code execution. "
                "Delete the FLASK_DEBUG env var from the hosting dashboard."
            )
            raise RuntimeError(msg)

        _db_url = (os.environ.get("DATABASE_URL") or "").strip()
        if "sqlite" in _db_url:
            msg = (
                "CRITICAL ERROR: DATABASE_URL points to SQLite in Production. "
                "SQLite does not support concurrent Gunicorn workers. "
                "Set DATABASE_URL to a PostgreSQL connection string."
            )
            raise RuntimeError(msg)

        if os.environ.get("HOST_EXECUTION_ENABLED") == "1":
            msg = (
                "CRITICAL ERROR: HOST_EXECUTION_ENABLED=1 is not permitted in Production. "
                "Running untrusted student code as a direct child of the app has no "
                "namespace/uid/network isolation. Untrusted code requires the Docker "
                "sandbox. Delete the HOST_EXECUTION_ENABLED env var from the hosting "
                "dashboard."
            )
            raise RuntimeError(msg)

        allowed_origins = (os.environ.get("ALLOWED_ORIGINS") or "").strip()
        if allowed_origins == "*" or any(
            origin.strip() == "*" for origin in allowed_origins.split(",")
        ):
            msg = "CRITICAL ERROR: ALLOWED_ORIGINS must not be '*' in Production. Set an explicit allowlist."  # noqa: E501
            raise RuntimeError(msg)

        # Ensure sandbox images are pinned by SHA256 digest
        from flask import current_app  # noqa: PLC0415
        _images = current_app.config.get("SANDBOX_IMAGES", {})
        for lang, img in _images.items():
            if "@sha256:" not in img:
                msg = (
                    f"CRITICAL ERROR: Sandbox image for '{lang}' ({img}) "
                    "is not pinned by SHA256 digest. Append @sha256:<digest>."
                )
                raise RuntimeError(msg)

        cls._check_storage_uris()
        cls._warn_redis_config()

    @classmethod
    def _check_storage_uris(cls):
        _rate_uri = (os.environ.get("RATE_LIMIT_STORAGE_URI") or "").strip()
        _blacklist_uri = (os.environ.get("JWT_BLACKLIST_STORAGE_URI") or "").strip()
        _checks = [
            ("RATE_LIMIT_STORAGE_URI", _rate_uri),
            ("JWT_BLACKLIST_STORAGE_URI", _blacklist_uri),
        ]
        for name, uri in _checks:
            if not uri:
                continue
            if "${{" in uri:
                msg = (
                    f"CRITICAL ERROR: {name} has unresolved platform ref ({uri}). "
                    "Provision Redis (New → Database → Redis) or "
                    f"delete {name} from env vars (app auto-detects REDIS_URL)."
                )
                raise RuntimeError(msg)
            if uri.startswith("/"):
                msg = (
                    f"CRITICAL ERROR: {name} starts with '/' ({uri}). "
                    "Unresolved ${{Redis.REDIS_URL}} reference — Redis service not linked. "
                    "Delete this env var — the app auto-detects REDIS_URL."
                )
                raise RuntimeError(msg)
            if not uri.startswith(("redis://", "memory://", "mongodb://", "sentinel://")):
                msg = (
                    f"CRITICAL ERROR: {name} has unknown scheme ({uri}). "
                    "Delete this env var to let the app auto-detect from REDIS_URL, "
                    "or set a valid Redis URI like redis://.../0."
                )
                raise RuntimeError(msg)

    @classmethod
    def _warn_redis_config(cls):
        from flask import current_app  # noqa: PLC0415

        _has_redis = bool(os.environ.get("REDIS_URL"))
        _rate_set = bool(os.environ.get("RATE_LIMIT_STORAGE_URI"))
        _blacklist_set = bool(os.environ.get("JWT_BLACKLIST_STORAGE_URI"))
        _blacklist_enabled = os.environ.get("JWT_BLACKLIST_ENABLED", "").strip()

        if not _has_redis:
            current_app.logger.warning(
                "Production: No REDIS_URL detected. Rate limits are process-local "
                "(per-worker memory). "
                "Provision a Redis service and set REDIS_URL for global rate limiting."
            )
        elif not _rate_set:
            current_app.logger.info(
                "Production: Auto-detected REDIS_URL → using Redis for rate limiting."
            )

        if _has_redis and not _blacklist_set and not _blacklist_enabled:
            current_app.logger.info(
                "Production: Auto-detected REDIS_URL → JWT blacklist enabled automatically."
            )
        elif not _has_redis and _blacklist_enabled not in {"1", "true", "yes"}:
            current_app.logger.warning(
                "Production: JWT revocation is process-local (cleared on worker restart). "
                "Set REDIS_URL for durable global revocation."
            )


class TestingConfig(BaseConfig):
    """Used by pytest. Overrides point to an in-memory SQLite DB."""

    TESTING: bool = True
    DEBUG: bool = False

    # In-memory SQLite: StaticPool keeps all connections on the same DB
    SQLALCHEMY_DATABASE_URI: str = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS: ClassVar[dict] = {
        "connect_args": {"check_same_thread": False},
        "poolclass": StaticPool,
    }

    WTF_CSRF_ENABLED: bool = False  # no CSRF token needed in test client
    RATELIMIT_ENABLED: bool = False  # disable per-test rate-limit pollution
    JWT_COOKIE_SECURE: bool = False  # allow cookies over HTTP in tests
    # Enforced by _init_extensions(): revocation state must stay process-local in pytest.
    JWT_BLACKLIST_ENABLED: bool = False


# Map name → class for create_app(config_name="testing") style
config_map = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
    "default": DevelopmentConfig,
}
