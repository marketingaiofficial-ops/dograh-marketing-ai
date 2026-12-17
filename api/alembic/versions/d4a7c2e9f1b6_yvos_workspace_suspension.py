"""YourVoiceOS: platform admin can suspend a workspace and grant white-label
(fork, add-only: new columns on the add-on table yvos_org_settings).

Revision ID: d4a7c2e9f1b6
Revises: b7e1c4a9d2f3
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "d4a7c2e9f1b6"
down_revision = "b7e1c4a9d2f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "yvos_org_settings",
        sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "yvos_org_settings", sa.Column("suspended_reason", sa.Text(), nullable=True)
    )
    op.add_column(
        "yvos_org_settings", sa.Column("suspended_by", sa.Integer(), nullable=True)
    )
    op.add_column(
        "yvos_org_settings",
        sa.Column("suspend_saved_call_limit", sa.JSON(), nullable=True),
    )
    op.add_column(
        "yvos_org_settings",
        sa.Column(
            "white_label_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )


def downgrade() -> None:
    op.drop_column("yvos_org_settings", "white_label_enabled")
    op.drop_column("yvos_org_settings", "suspend_saved_call_limit")
    op.drop_column("yvos_org_settings", "suspended_by")
    op.drop_column("yvos_org_settings", "suspended_reason")
    op.drop_column("yvos_org_settings", "suspended_at")
