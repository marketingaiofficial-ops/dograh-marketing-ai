"""Request and response bodies for the YourVoiceOS add-ons (fork, add-only)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


# --- Billing -------------------------------------------------------------
class PlanOut(BaseModel):
    id: int
    name: str
    description: str | None = None
    price_per_minute_paise: int
    billing_increment_seconds: int
    is_default: bool
    is_active: bool


class PlanIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    price_per_minute_paise: int = Field(ge=0, le=10_000_000)
    billing_increment_seconds: int = Field(default=1, ge=1, le=60)
    is_default: bool = False
    is_active: bool = True


class BillingProfileIn(BaseModel):
    billing_name: str | None = Field(default=None, max_length=200)
    billing_email: str | None = Field(default=None, max_length=200)
    gstin: str | None = Field(default=None, max_length=15)
    billing_address: str | None = Field(default=None, max_length=500)
    state_code: str | None = Field(default=None, max_length=2)
    low_balance_paise: int | None = Field(default=None, ge=0)


class UsageSummary(BaseModel):
    calls: int
    seconds: int
    spent_paise: int


class BillingAccountOut(BaseModel):
    enabled: bool
    balance_paise: int | None = None
    low_balance_paise: int | None = None
    paused: bool = False
    plan: PlanOut | None = None
    billing_name: str | None = None
    billing_email: str | None = None
    gstin: str | None = None
    billing_address: str | None = None
    state_code: str | None = None
    usage_this_month: UsageSummary | None = None
    online_payments: bool = False
    min_topup_paise: int = 0
    gst_rate_bps: int = 0


class LedgerEntryOut(BaseModel):
    id: int
    kind: str
    amount_paise: int
    balance_after_paise: int
    workflow_run_id: int | None = None
    billed_seconds: int | None = None
    description: str | None = None
    created_at: datetime | None = None


class LedgerPage(BaseModel):
    entries: list[LedgerEntryOut]
    total: int


class TopupIn(BaseModel):
    amount_paise: int = Field(gt=0, le=100_000_000)


class TopupOrderOut(BaseModel):
    key_id: str
    razorpay_order_id: str
    amount_paise: int
    gst_paise: int
    total_paise: int
    currency: str
    name: str
    prefill_email: str | None = None
    prefill_name: str | None = None


class TopupConfirmIn(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


class InvoiceOut(BaseModel):
    id: int
    number: str
    issued_at: datetime | None = None
    taxable_paise: int
    cgst_paise: int
    sgst_paise: int
    igst_paise: int
    total_paise: int


class TopupConfirmOut(BaseModel):
    balance_paise: int
    invoice: InvoiceOut | None = None


# --- Admin ---------------------------------------------------------------
class CustomerOut(BaseModel):
    organization_id: int
    name: str | None = None
    created_at: datetime | None = None
    deleted: bool = False
    owner_email: str | None = None
    members: int = 0
    billing_enabled: bool = False
    plan_id: int | None = None
    plan_name: str | None = None
    balance_paise: int | None = None
    paused: bool = False
    calls_this_period: int = 0
    billed_seconds_this_period: int = 0
    spent_paise_this_period: int = 0
    last_call_at: datetime | None = None


class EnableBillingIn(BaseModel):
    plan_id: int | None = None
    opening_credit_paise: int | None = Field(default=None, ge=0)


class ChangePlanIn(BaseModel):
    plan_id: int


class AdjustIn(BaseModel):
    amount_paise: int
    note: str = Field(min_length=1, max_length=200)


# --- Webhook signing -----------------------------------------------------
class WebhookSigningOut(BaseModel):
    enabled: bool
    secret: str | None = None
    timestamp_header: str
    signature_header: str


# --- API key scopes ------------------------------------------------------
class ApiKeyScopesOut(BaseModel):
    scopable_permissions: list[str]
    presets: dict[str, list[str]]
    scopes: dict[int, list[str]]
    enforced: bool


class ApiKeyScopeIn(BaseModel):
    # null = no limit (the key acts with its creator's whole role).
    permissions: list[str] | None = None


# --- Deletion ------------------------------------------------------------
class EraseWorkspaceIn(BaseModel):
    organization_id: int
    confirmation: str


class DeletionLogOut(BaseModel):
    id: int
    kind: str
    target: str
    actor_user_id: int | None = None
    details: dict
    created_at: datetime | None = None


# --- Branding ------------------------------------------------------------
class BrandingIn(BaseModel):
    brand_name: str | None = None
    logo_url: str | None = None
    primary_color: str | None = None
    support_email: str | None = None
    hide_powered_by: bool = False
    custom_domain: str | None = None


class BrandingOut(BaseModel):
    brand_name: str | None = None
    logo_url: str | None = None
    primary_color: str | None = None
    support_email: str | None = None
    hide_powered_by: bool = False
    custom_domain: str | None = None
