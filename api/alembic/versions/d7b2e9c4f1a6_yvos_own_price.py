"""YourVoiceOS: a price per minute agreed with one customer (fork, add-only:
one new empty column on a yvos_* table).

Revision ID: d7b2e9c4f1a6
Revises: c6f1a8d3e7b2
Create Date: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op

revision = "d7b2e9c4f1a6"
down_revision = "c6f1a8d3e7b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "yvos_billing_accounts",
        sa.Column("own_price_paise", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("yvos_billing_accounts", "own_price_paise")
