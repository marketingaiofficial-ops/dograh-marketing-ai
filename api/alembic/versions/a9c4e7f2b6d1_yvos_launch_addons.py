"""YourVoiceOS: low-balance alerts and simulator test cases (fork, add-only:
two new yvos_* tables, no change to existing tables).

Revision ID: a9c4e7f2b6d1
Revises: e2b5d8f1a3c7
Create Date: 2026-12-25
"""

import sqlalchemy as sa
from alembic import op

revision = "a9c4e7f2b6d1"
down_revision = "e2b5d8f1a3c7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "yvos_balance_alerts",
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("level", sa.String(length=8), nullable=False),
        sa.Column("balance_paise", sa.BigInteger(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "yvos_test_cases",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "workflow_id",
            sa.Integer(),
            sa.ForeignKey("workflows.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("persona", sa.Text(), nullable=False),
        sa.Column("criteria", sa.JSON(), nullable=False),
        sa.Column("max_turns", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("last_result", sa.JSON(), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_yvos_test_cases_organization_id", "yvos_test_cases", ["organization_id"]
    )
    op.create_index(
        "ix_yvos_test_cases_workflow_id", "yvos_test_cases", ["workflow_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_yvos_test_cases_workflow_id", table_name="yvos_test_cases")
    op.drop_index("ix_yvos_test_cases_organization_id", table_name="yvos_test_cases")
    op.drop_table("yvos_test_cases")
    op.drop_table("yvos_balance_alerts")
