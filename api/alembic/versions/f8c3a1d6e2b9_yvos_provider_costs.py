"""YourVoiceOS: provider cost per call and platform-shared keys (fork,
add-only: two new yvos_* tables, two new columns on yvos_billing_ledger and
one on yvos_billing_accounts; no Dograh table is touched).

Seeds the provider rate card with the prices checked on 17 Dec 2026
(Sarvam and Google price pages, Vobiz plan page). US dollar prices are
converted at Rs 90 per dollar. Every rate can be edited in Admin, Profit.

Revision ID: f8c3a1d6e2b9
Revises: e2b5d8f1a3c7
Create Date: 2026-12-17
"""

import sqlalchemy as sa
from alembic import op

revision = "f8c3a1d6e2b9"
down_revision = "e2b5d8f1a3c7"
branch_labels = None
depends_on = None

# kind, match, label, paise in, paise out
SEED_RATES = [
    ("phone", "*", "Phone line, any carrier (Vobiz from Rs 0.42/min)", 42, None),
    ("stt", "saaras", "Sarvam saaras speech to text", 49, None),
    ("stt", "saarika", "Sarvam saarika speech to text", 49, None),
    ("tts", "bulbulv3", "Sarvam bulbul v3 voice", 300, None),
    ("tts", "bulbulv4", "Sarvam bulbul v4 voice", 200, None),
    ("llm", "sarvam105b", "Sarvam 105B", 1000, 2500),
    ("llm", "gemini25flashlite", "Gemini 2.5 Flash-Lite", 900, 3600),
    ("llm", "gemini25flash", "Gemini 2.5 Flash", 2700, 22500),
    ("llm", "gemini3flash", "Gemini 3 Flash", 4500, 27000),
    ("llm", "gemini35flashlite", "Gemini 3.5 Flash-Lite", 2700, 22500),
    ("live", "gemini", "Gemini Live speech to speech", 207, None),
]


def upgrade() -> None:
    op.add_column(
        "yvos_billing_ledger", sa.Column("cost_paise", sa.BigInteger(), nullable=True)
    )
    op.add_column(
        "yvos_billing_ledger", sa.Column("cost_detail", sa.JSON(), nullable=True)
    )
    op.add_column(
        "yvos_billing_accounts",
        sa.Column(
            "platform_pays_providers",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    rates = op.create_table(
        "yvos_provider_rates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("match", sa.String(length=128), nullable=False),
        sa.Column("label", sa.String(length=128), nullable=False),
        sa.Column("price_in_paise", sa.Numeric(14, 4), nullable=False),
        sa.Column("price_out_paise", sa.Numeric(14, 4), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("kind", "match", name="uq_yvos_rate_kind_match"),
    )
    op.bulk_insert(
        rates,
        [
            {
                "kind": kind,
                "match": match,
                "label": label,
                "price_in_paise": price_in,
                "price_out_paise": price_out,
                "is_active": True,
            }
            for kind, match, label, price_in, price_out in SEED_RATES
        ],
    )
    op.create_table(
        "yvos_platform_connections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("connection_uuid", sa.String(length=36), nullable=False),
        sa.Column("source_organization_id", sa.Integer(), nullable=False),
        sa.Column("source_connection_uuid", sa.String(length=36), nullable=False),
        sa.Column("source_revision", sa.Integer(), nullable=False),
        sa.Column("shared_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("connection_uuid", name="uq_yvos_platform_conn_uuid"),
        sa.UniqueConstraint(
            "organization_id", "source_connection_uuid", name="uq_yvos_platform_conn"
        ),
    )


def downgrade() -> None:
    op.drop_table("yvos_platform_connections")
    op.drop_table("yvos_provider_rates")
    op.drop_column("yvos_billing_accounts", "platform_pays_providers")
    op.drop_column("yvos_billing_ledger", "cost_detail")
    op.drop_column("yvos_billing_ledger", "cost_paise")
