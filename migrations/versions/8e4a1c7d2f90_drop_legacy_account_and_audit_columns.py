"""drop legacy account and audit columns

Revision ID: 8e4a1c7d2f90
Revises: c3d9e7a15b64
Create Date: 2026-12-03 00:00:00.000000

Removes three columns that no code path writes or reads:

* users.github_id — GitHub OAuth was removed.
* audit_logs.total_tokens / ip_address — never written by _write_audit_log.
"""

from alembic import op
import sqlalchemy as sa


revision = "8e4a1c7d2f90"
down_revision = "c3d9e7a15b64"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("audit_logs") as batch_op:
        batch_op.drop_column("total_tokens")
        batch_op.drop_column("ip_address")

    op.drop_index("ix_users_github_id", table_name="users")
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("github_id")


def downgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("github_id", sa.String(length=100), nullable=True))
    op.create_index("ix_users_github_id", "users", ["github_id"], unique=True)

    with op.batch_alter_table("audit_logs") as batch_op:
        batch_op.add_column(
            sa.Column("total_tokens", sa.Integer(), nullable=False, server_default=sa.text("0"))
        )
        batch_op.add_column(sa.Column("ip_address", sa.String(length=45), nullable=True))
