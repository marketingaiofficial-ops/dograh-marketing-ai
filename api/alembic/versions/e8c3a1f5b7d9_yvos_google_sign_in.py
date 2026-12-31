"""YourVoiceOS: platform settings and Google sign-in links (fork, add-only: two
new yvos_* tables, no change to existing tables).

Revision ID: e8c3a1f5b7d9
Revises: d7b2e9c4f1a6
Create Date: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op

revision = "e8c3a1f5b7d9"
down_revision = "d7b2e9c4f1a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "yvos_platform_settings",
        sa.Column("key", sa.String(length=64), primary_key=True),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "yvos_google_accounts",
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("google_id", sa.String(length=255), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("yvos_google_accounts")
    op.drop_table("yvos_platform_settings")
