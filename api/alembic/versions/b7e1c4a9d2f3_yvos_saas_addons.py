"""YourVoiceOS SaaS add-ons: scoped API keys, webhook signing, branding,
INR wallet billing, invoices, deletion log (fork, add-only: new tables only).
"""

import sqlalchemy as sa
from alembic import op

revision = "b7e1c4a9d2f3"
down_revision = "7382d3120bcd"
branch_labels = None
depends_on = None


def _ts(name, **kw):
    return sa.Column(name, sa.DateTime(timezone=True), **kw)


def upgrade() -> None:
    op.create_table(
        "yvos_api_key_scopes",
        sa.Column(
            "api_key_id",
            sa.Integer(),
            sa.ForeignKey("api_keys.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("permissions", sa.JSON(), nullable=False),
        _ts("updated_at", nullable=True),
    )
    op.create_table(
        "yvos_org_settings",
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("webhook_signing_secret", sa.String(), nullable=True),
        sa.Column("branding", sa.JSON(), nullable=False),
        sa.Column("custom_domain", sa.String(), nullable=True, unique=True),
        _ts("updated_at", nullable=True),
    )
    op.create_table(
        "yvos_billing_plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("price_per_minute_paise", sa.Integer(), nullable=False),
        sa.Column(
            "billing_increment_seconds",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
        _ts("created_at", nullable=True),
    )
    op.create_table(
        "yvos_billing_accounts",
        sa.Column(
            "organization_id",
            sa.Integer(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "plan_id",
            sa.Integer(),
            sa.ForeignKey("yvos_billing_plans.id"),
            nullable=False,
        ),
        sa.Column("balance_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "low_balance_paise", sa.BigInteger(), nullable=False, server_default="10000"
        ),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default="false"),
        _ts("paused_at", nullable=True),
        sa.Column("saved_call_limit", sa.JSON(), nullable=True),
        _ts("billing_started_at", nullable=False, server_default=sa.func.now()),
        sa.Column("billing_name", sa.String(), nullable=True),
        sa.Column("billing_email", sa.String(), nullable=True),
        sa.Column("gstin", sa.String(), nullable=True),
        sa.Column("billing_address", sa.Text(), nullable=True),
        sa.Column("state_code", sa.String(2), nullable=True),
        _ts("created_at", nullable=True),
        _ts("updated_at", nullable=True),
    )
    op.create_table(
        "yvos_billing_ledger",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("balance_after_paise", sa.BigInteger(), nullable=False),
        sa.Column("workflow_run_id", sa.Integer(), nullable=True, unique=True),
        sa.Column("order_id", sa.Integer(), nullable=True, unique=True),
        sa.Column("billed_seconds", sa.Integer(), nullable=True),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        _ts("created_at", nullable=True),
    )
    op.create_index(
        "ix_yvos_billing_ledger_org_created",
        "yvos_billing_ledger",
        ["organization_id", "created_at"],
    )
    op.create_table(
        "yvos_billing_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False, index=True),
        sa.Column("razorpay_order_id", sa.String(), nullable=False, unique=True),
        sa.Column("razorpay_payment_id", sa.String(), nullable=True, unique=True),
        sa.Column("amount_paise", sa.BigInteger(), nullable=False),
        sa.Column("gst_paise", sa.BigInteger(), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="created"),
        sa.Column("created_by", sa.Integer(), nullable=True),
        _ts("created_at", nullable=True),
        _ts("paid_at", nullable=True),
    )
    op.create_table(
        "yvos_invoices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False, index=True),
        sa.Column("number", sa.String(), nullable=False, unique=True),
        sa.Column("order_id", sa.Integer(), nullable=True, unique=True),
        _ts("issued_at", nullable=True),
        sa.Column("taxable_paise", sa.BigInteger(), nullable=False),
        sa.Column("cgst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("sgst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("igst_paise", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("seller", sa.JSON(), nullable=False),
        sa.Column("buyer", sa.JSON(), nullable=False),
        sa.Column("lines", sa.JSON(), nullable=False),
    )
    op.create_table(
        "yvos_counters",
        sa.Column("name", sa.String(), primary_key=True),
        sa.Column("value", sa.BigInteger(), nullable=False, server_default="0"),
    )
    op.create_table(
        "yvos_deletion_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organization_id", sa.Integer(), nullable=False, index=True),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("target", sa.String(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        _ts("created_at", nullable=True),
    )


def downgrade() -> None:
    for table in (
        "yvos_deletion_log",
        "yvos_counters",
        "yvos_invoices",
        "yvos_billing_orders",
        "yvos_billing_ledger",
        "yvos_billing_accounts",
        "yvos_billing_plans",
        "yvos_org_settings",
        "yvos_api_key_scopes",
    ):
        op.drop_table(table)
