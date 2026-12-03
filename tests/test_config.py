import pytest

from app_pkg.config import _normalize_db_url


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgres://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql+psycopg2://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ('  "postgresql://u:p@h/db?sslmode=require"  ', "postgresql+psycopg://u:p@h/db?sslmode=require"),
        ("DATABASE_URL=postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("psql 'postgresql://u:p@h/db'", "postgresql+psycopg://u:p@h/db"),
        ("sqlite:///app.db", "sqlite:///app.db"),
    ],
)
def test_normalize_db_url_forces_psycopg3(raw, expected):
    assert _normalize_db_url(raw) == expected
