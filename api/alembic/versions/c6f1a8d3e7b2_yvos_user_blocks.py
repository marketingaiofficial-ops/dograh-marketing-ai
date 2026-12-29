"""YourVoiceOS: blocked users (fork, add-only: one new yvos_* table, no change
to existing tables).

Revision ID: c6f1a8d3e7b2
Revises: b4d8e2f6a1c5
Create Date: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op

revision = "c6f1a8d3e7b2"
down_revision = "b4d8e2f6a1c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "yvos_user_blocks",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("blocked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column("blocked_by", sa.Integer(), nullable=True),
        sa.Column("password_hash", sa.String(), nullable=True),
    )


def downgrade() -> None:
    # A blocked person's password lives only here; give it back first.
    op.execute(
        "UPDATE users SET password_hash = b.password_hash "
        "FROM yvos_user_blocks b "
        "WHERE b.user_id = users.id AND users.password_hash IS NULL"
    )
    op.drop_table("yvos_user_blocks")
