"""YourVoiceOS add-on tables (fork, add-only).

Every table here is new and prefixed ``yvos_``. Nothing in Dograh's own code
reads them, so a workspace that never uses an add-on behaves exactly as it
did before. Money is stored in paise (1 rupee = 100 paise) as integers so
no rounding error can creep into balances.

Ledger and invoice rows deliberately carry ``organization_id`` without a
foreign key: GST rules need invoices kept for years even after a customer's
workspace is erased.
"""

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)

from api.db.models import Base


def _now():
    return datetime.now(UTC)


class YvosApiKeyScopeModel(Base):
    """UNUSED since Dec 17 (API key limits removed at the owner's request;
    table kept because migration b7e1c4a9d2f3 is already applied).

    Limited an API key to a chosen set of permissions.

    A key with no row here keeps Dograh's behaviour: it acts with its
    creator's full role. A row can only narrow that, never widen it.
    """

    __tablename__ = "yvos_api_key_scopes"

    api_key_id = Column(
        Integer, ForeignKey("api_keys.id", ondelete="CASCADE"), primary_key=True
    )
    permissions = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now)


class YvosOrgSettingsModel(Base):
    """Per-workspace add-on settings: white-label branding (only when a
    platform admin turned it on) and admin suspension. The signing column is
    unused (webhook signing removed Dec 17; column kept so the already-applied
    migration stays valid)."""

    __tablename__ = "yvos_org_settings"

    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    webhook_signing_secret = Column(String, nullable=True)
    branding = Column(JSON, nullable=False, default=dict)
    custom_domain = Column(String, nullable=True, unique=True)
    # Platform admin suspension: new calls blocked while set (see
    # api/services/yvos/suspension.py). Added in migration d4a7c2e9f1b6.
    suspended_at = Column(DateTime(timezone=True), nullable=True)
    suspended_reason = Column(Text, nullable=True)
    suspended_by = Column(Integer, nullable=True)
    suspend_saved_call_limit = Column(JSON, nullable=True)
    # White-label is a paid extra: off until a platform admin turns it on.
    white_label_enabled = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now)


class YvosBillingPlanModel(Base):
    __tablename__ = "yvos_billing_plans"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    price_per_minute_paise = Column(Integer, nullable=False)
    # 1 = per-second billing, 60 = every started minute is charged in full.
    billing_increment_seconds = Column(Integer, nullable=False, default=1)
    is_default = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=_now)


class YvosBillingAccountModel(Base):
    """Prepaid wallet of one workspace. Workspaces without a row are not billed."""

    __tablename__ = "yvos_billing_accounts"

    organization_id = Column(
        Integer, ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    plan_id = Column(Integer, ForeignKey("yvos_billing_plans.id"), nullable=False)
    balance_paise = Column(BigInteger, nullable=False, default=0)
    low_balance_paise = Column(BigInteger, nullable=False, default=10000)
    paused = Column(Boolean, nullable=False, default=False)
    paused_at = Column(DateTime(timezone=True), nullable=True)
    # The workspace's CONCURRENT_CALL_LIMIT setting before we paused it, so a
    # top-up restores exactly what was there. {"present": bool, "value": ...}
    saved_call_limit = Column(JSON, nullable=True)
    # Only calls that started at or after this moment are charged.
    billing_started_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    billing_name = Column(String, nullable=True)
    billing_email = Column(String, nullable=True)
    gstin = Column(String, nullable=True)
    billing_address = Column(Text, nullable=True)
    state_code = Column(String(2), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now)


class YvosBillingLedgerModel(Base):
    __tablename__ = "yvos_billing_ledger"

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, nullable=False)
    # topup | call | adjustment | trial
    kind = Column(String(32), nullable=False)
    amount_paise = Column(BigInteger, nullable=False)
    balance_after_paise = Column(BigInteger, nullable=False)
    # One charge per call, ever: the unique index makes charging idempotent.
    workflow_run_id = Column(Integer, nullable=True, unique=True)
    order_id = Column(Integer, nullable=True, unique=True)
    billed_seconds = Column(Integer, nullable=True)
    description = Column(String, nullable=True)
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)

    __table_args__ = (
        Index("ix_yvos_billing_ledger_org_created", "organization_id", "created_at"),
    )


class YvosBillingOrderModel(Base):
    """A Razorpay top-up order: wallet credit plus GST on it."""

    __tablename__ = "yvos_billing_orders"

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, nullable=False, index=True)
    razorpay_order_id = Column(String, nullable=False, unique=True)
    razorpay_payment_id = Column(String, nullable=True, unique=True)
    amount_paise = Column(BigInteger, nullable=False)
    gst_paise = Column(BigInteger, nullable=False)
    total_paise = Column(BigInteger, nullable=False)
    # created | paid
    status = Column(String(16), nullable=False, default="created")
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)
    paid_at = Column(DateTime(timezone=True), nullable=True)


class YvosInvoiceModel(Base):
    __tablename__ = "yvos_invoices"

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, nullable=False, index=True)
    number = Column(String, nullable=False, unique=True)
    order_id = Column(Integer, nullable=True, unique=True)
    issued_at = Column(DateTime(timezone=True), default=_now)
    taxable_paise = Column(BigInteger, nullable=False)
    cgst_paise = Column(BigInteger, nullable=False, default=0)
    sgst_paise = Column(BigInteger, nullable=False, default=0)
    igst_paise = Column(BigInteger, nullable=False, default=0)
    total_paise = Column(BigInteger, nullable=False)
    seller = Column(JSON, nullable=False, default=dict)
    buyer = Column(JSON, nullable=False, default=dict)
    lines = Column(JSON, nullable=False, default=list)


class YvosCounterModel(Base):
    """Gap-free counters (invoice numbers per financial year)."""

    __tablename__ = "yvos_counters"

    name = Column(String, primary_key=True)
    value = Column(BigInteger, nullable=False, default=0)


class YvosDeletionLogModel(Base):
    """Proof of what was erased, when and by whom (DPDP requests)."""

    __tablename__ = "yvos_deletion_log"

    id = Column(Integer, primary_key=True)
    organization_id = Column(Integer, nullable=False, index=True)
    actor_user_id = Column(Integer, nullable=True)
    # call | workspace
    kind = Column(String(32), nullable=False)
    target = Column(String, nullable=False)
    details = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), default=_now)


class YvosEmailLogModel(Base):
    """Account emails already sent once per user (welcome, admin alert), so a
    restart or a second worker never sends them twice."""

    __tablename__ = "yvos_email_log"
    __table_args__ = (UniqueConstraint("user_id", "kind", name="uq_yvos_email_log"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # welcome | signup_alert
    kind = Column(String(32), nullable=False)
    sent = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=_now)


class YvosPasswordResetModel(Base):
    """One-time password reset links (only a SHA-256 of the token is kept)."""

    __tablename__ = "yvos_password_resets"

    id = Column(Integer, primary_key=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash = Column(String(64), nullable=False, unique=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_now)
