"""YourVoiceOS: audit log (fork, add-only: one new yvos_* table, no change to
existing tables).

Revision ID: b4d8e2f6a1c5
Revises: c3e9a7f4b1d8
Create Date: 2026-12-26
"""

import sqlalchemy as sa
from alembic import op

revision = "b4d8e2f6a1c5"
down_revision = "c3e9a7f4b1d8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "yvos_audit_logs",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("module", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=True),
        sa.Column("resource_name", sa.String(length=300), nullable=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("user_email", sa.String(length=320), nullable=True),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("api_key_prefix", sa.String(length=16), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=300), nullable=True),
        sa.Column("changes", sa.JSON(), nullable=False),
        sa.Column("meta", sa.JSON(), nullable=False),
    )
    op.create_index(
        "ix_yvos_audit_logs_org_created",
        "yvos_audit_logs",
        ["organization_id", "created_at", "id"],
    )
    op.create_index(
        "ix_yvos_audit_logs_org_resource",
        "yvos_audit_logs",
        ["organization_id", "resource_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_yvos_audit_logs_org_resource", table_name="yvos_audit_logs")
    op.drop_index("ix_yvos_audit_logs_org_created", table_name="yvos_audit_logs")
    op.drop_table("yvos_audit_logs")
