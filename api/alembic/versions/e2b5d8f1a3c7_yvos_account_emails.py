"""YourVoiceOS: account emails (welcome once per user) and password reset
links (fork, add-only: two new yvos_* tables and one counter row).

The counter row ``welcome_email_cutoff`` holds the time this migration ran
(Unix seconds): only people who sign up after it get a welcome email, so
existing users are never emailed out of the blue.

Revision ID: e2b5d8f1a3c7
Revises: d4a7c2e9f1b6
Create Date: 2026-12-17
"""

import time

import sqlalchemy as sa
from alembic import op

revision = "e2b5d8f1a3c7"
down_revision = "d4a7c2e9f1b6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "yvos_email_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("sent", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("user_id", "kind", name="uq_yvos_email_log"),
    )
    op.create_index("ix_yvos_email_log_user_id", "yvos_email_log", ["user_id"])
    op.create_table(
        "yvos_password_resets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_yvos_password_resets_user_id", "yvos_password_resets", ["user_id"]
    )
    op.execute(
        sa.text(
            "INSERT INTO yvos_counters (name, value) VALUES "
            "('welcome_email_cutoff', :v) ON CONFLICT (name) DO NOTHING"
        ).bindparams(v=int(time.time()))
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM yvos_counters WHERE name = 'welcome_email_cutoff'"))
    op.drop_index("ix_yvos_password_resets_user_id", table_name="yvos_password_resets")
    op.drop_table("yvos_password_resets")
    op.drop_index("ix_yvos_email_log_user_id", table_name="yvos_email_log")
    op.drop_table("yvos_email_log")
