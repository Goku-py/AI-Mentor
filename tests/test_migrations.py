"""Run the real Alembic chain on a temporary SQLite database.

The unit suite builds tables from models via db.create_all(), which never
executes migration SQL. This test catches a broken upgrade/downgrade.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _flask(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["FLASK_ENV"] = "development"
    env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    env.pop("TESTING", None)
    return subprocess.run(
        [sys.executable, "-m", "flask", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )


def test_migration_upgrade_downgrade_upgrade(tmp_path):
    db_path = tmp_path / "migration.db"
    _flask(db_path, "db", "upgrade")
    # base exercises every downgrade in the chain, not just the newest one.
    _flask(db_path, "db", "downgrade", "base")
    _flask(db_path, "db", "upgrade")

    con = sqlite3.connect(db_path)
    try:
        user_columns = {row[1] for row in con.execute("PRAGMA table_info(users)")}
        audit_columns = {row[1] for row in con.execute("PRAGMA table_info(audit_logs)")}
        user_indexes = {row[1] for row in con.execute("PRAGMA index_list(users)")}
    finally:
        con.close()

    assert "github_id" not in user_columns
    assert "ix_users_github_id" not in user_indexes
    assert "total_tokens" not in audit_columns
    assert "ip_address" not in audit_columns
