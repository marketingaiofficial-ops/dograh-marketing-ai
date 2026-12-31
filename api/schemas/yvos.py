"""Request and response bodies for the YourVoiceOS add-ons (fork, add-only)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from api.schemas.auth import SignupRequest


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
    # With the customer's own price in it, if they have one.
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
    # Set while the owner has been invited but has not joined yet.
    invited_owner_email: str | None = None
    members: int = 0
    billing_enabled: bool = False
    plan_id: int | None = None
    plan_name: str | None = None
    # Agreed with this customer; None means the plan's price.
    own_price_paise: int | None = None
    balance_paise: int | None = None
    paused: bool = False
    low_balance: bool = False
    suspended: bool = False
    white_label: bool = False
    # Signed up on this white-label customer's page.
    signed_up_under: int | None = None
    calls_this_period: int = 0
    # Real call time, billed or not.
    seconds_this_period: int = 0
    billed_seconds_this_period: int = 0
    spent_paise_this_period: int = 0
    last_call_at: datetime | None = None


class WhiteLabelCustomerOut(CustomerOut):
    """A customer with white label on, and the brand they saved."""

    brand_name: str | None = None
    logo_url: str | None = None
    primary_color: str | None = None
    support_email: str | None = None
    custom_domain: str | None = None
    hide_powered_by: bool = False
    # Workspaces that signed up on this customer's page.
    signups: int = 0
    invoices: int = 0
    invoiced_paise: int = 0


class PlatformInvoiceOut(InvoiceOut):
    organization_id: int
    organization_name: str | None = None


class PlatformInvoicePage(BaseModel):
    invoices: list[PlatformInvoiceOut]
    total: int
    # An invoice is made for each online top-up, so without it there are none.
    online_payments: bool


class EnableBillingIn(BaseModel):
    plan_id: int | None = None
    opening_credit_paise: int | None = Field(default=None, ge=0)


class CustomerTermsIn(BaseModel):
    """What was agreed with one customer. None means the usual: the plan's
    price, or the platform's normal number of calls at once."""

    own_price_paise: int | None = Field(ge=0, le=10_000_000)
    call_limit: int | None = Field(ge=1, le=1000)


class ChangePlanIn(BaseModel):
    plan_id: int


class AdjustIn(BaseModel):
    amount_paise: int
    note: str = Field(min_length=1, max_length=200)


# --- Webhook signing -----------------------------------------------------
class BrandingIn(BaseModel):
    brand_name: str | None = None
    logo_url: str | None = None
    primary_color: str | None = None
    support_email: str | None = None
    privacy_url: str | None = None
    terms_url: str | None = None
    hide_powered_by: bool = False
    # Whether new people can sign up on this customer's own address.
    allow_signup: bool = True
    custom_domain: str | None = None


class BrandingOut(BaseModel):
    brand_name: str | None = None
    logo_url: str | None = None
    primary_color: str | None = None
    support_email: str | None = None
    privacy_url: str | None = None
    terms_url: str | None = None
    hide_powered_by: bool = False
    allow_signup: bool = True
    custom_domain: str | None = None
    # Workspace view only; set by a platform admin. Public lookups leave it out.
    white_label_enabled: bool = False
    # The brand of the white-label customer this workspace signed up with.
    inherited: bool = False


class BrandSignupIn(SignupRequest):
    host: str | None = Field(default=None, max_length=253)


class BrandAccountOut(BaseModel):
    """Somebody who signed up on a white-label customer's page."""

    organization_id: int
    name: str | None = None
    owner_email: str | None = None
    created_at: datetime | None = None


class DomainCheckOut(BaseModel):
    domain: str
    # not_found: no DNS record yet. not_connected: opens something else.
    status: Literal["connected", "not_connected", "not_found"]


class SignInAddressIn(BaseModel):
    host: str = Field(max_length=260)


class SignInAddressOut(BaseModel):
    """May this person use the platform on this address? If not: why, and the
    address to use instead when there is one."""

    allowed: bool
    detail: str | None = None
    sign_in_at: str | None = None


class WhiteLabelIn(BaseModel):
    enabled: bool


class PeriodCalls(BaseModel):
    calls: int
    seconds: int


class DailyCalls(BaseModel):
    day: str  # YYYY-MM-DD in the asked time zone
    calls: int
    seconds: int


class PlatformOverviewOut(BaseModel):
    workspaces: int
    users: int
    new_users_this_month: int
    new_workspaces_this_month: int
    live_calls: int | None = None
    calls_today: PeriodCalls
    calls_week: PeriodCalls
    calls_month: PeriodCalls
    daily: list[DailyCalls]
    billing_enabled: int
    wallet_total_paise: int
    paused: int
    low_balance: int
    suspended: int
    topups_this_month_paise: int
    charged_this_month_paise: int
    invoiced_this_month_paise: int


class PlatformUserWorkspace(BaseModel):
    organization_id: int
    name: str | None = None
    role: str | None = None


class PlatformUserOut(BaseModel):
    id: int
    email: str | None = None
    created_at: datetime | None = None
    is_superuser: bool = False
    blocked_at: datetime | None = None
    blocked_reason: str | None = None
    workspaces: list[PlatformUserWorkspace]


class LoginAsUserOut(BaseModel):
    id: int
    email: str | None = None
    organization_id: int | None = None


class LoginAsOut(BaseModel):
    token: str
    expires_in: int
    user: LoginAsUserOut


class PlatformUserPage(BaseModel):
    users: list[PlatformUserOut]
    total: int


class WorkspaceMemberOut(BaseModel):
    user_id: int
    email: str | None = None
    role: str | None = None
    is_superuser: bool = False
    # False when this person last used another workspace: signing in as them
    # opens that one.
    opens_here: bool = True


class PlatformCallOut(BaseModel):
    id: int
    workflow_id: int
    agent: str | None = None
    organization_id: int | None = None
    organization_name: str | None = None
    mode: str | None = None
    call_type: str | None = None
    is_completed: bool = False
    seconds: int = 0
    phone_number: str | None = None
    outcome: str | None = None
    recording_url: str | None = None
    transcript_url: str | None = None
    created_at: datetime | None = None
    charged_paise: int | None = None


class PlatformCallPage(BaseModel):
    calls: list[PlatformCallOut]
    total: int


class WorkspaceCallOut(BaseModel):
    id: int
    workflow_id: int
    agent: str | None = None
    mode: str | None = None
    created_at: datetime | None = None
    seconds: int = 0


class WorkspaceDetailOut(BaseModel):
    organization_id: int
    name: str | None = None
    created_at: datetime | None = None
    deleted: bool = False
    # Set while the owner has been invited but has not joined yet.
    invited_owner_email: str | None = None
    owner_invite_expires_at: datetime | None = None
    # Agreed with this customer; None means the usual price or limit.
    own_price_paise: int | None = None
    call_limit: int | None = None
    default_call_limit: int
    members: list[WorkspaceMemberOut]
    agents: int
    api_keys: int
    calls_total: int
    calls_this_month: int
    live_calls: int | None = None
    recent_calls: list[WorkspaceCallOut]
    suspended: bool = False
    suspended_at: datetime | None = None
    suspended_reason: str | None = None
    billing: BillingAccountOut
    branding: BrandingOut


class SuspendIn(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


class SystemCheck(BaseModel):
    name: str
    ok: bool
    detail: str | None = None


class SystemStatusOut(BaseModel):
    version: str
    deployment_mode: str
    checks: list[SystemCheck]
    online_payments: bool
    billing_seller_configured: bool


class PasswordResetAvailableOut(BaseModel):
    available: bool


class PasswordResetRequestIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)


class PasswordResetConfirmIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=1, max_length=200)


# --- Provider costs, profit and platform keys -------------------------------
class ProviderRateOut(BaseModel):
    id: int
    kind: str
    match: str
    label: str
    unit: str
    price_in_paise: float
    price_out_paise: float | None = None
    price_audio_in_paise: float | None = None
    price_audio_out_paise: float | None = None
    is_active: bool


class ProviderRateIn(BaseModel):
    kind: str = Field(pattern="^(phone|stt|tts|llm|live)$")
    match: str = Field(min_length=1, max_length=128)
    label: str = Field(min_length=1, max_length=128)
    price_in_paise: float = Field(ge=0, le=10_000_000)
    price_out_paise: float | None = Field(default=None, ge=0, le=10_000_000)
    price_audio_in_paise: float | None = Field(default=None, ge=0, le=10_000_000)
    price_audio_out_paise: float | None = Field(default=None, ge=0, le=10_000_000)
    is_active: bool = True


class ProfitRow(BaseModel):
    calls: int
    seconds: int
    revenue_paise: int
    cost_paise: int
    margin_paise: int


class ProfitTotals(ProfitRow):
    calls_without_cost: int = 0


class ProfitDay(ProfitRow):
    day: datetime


class ProfitCustomer(ProfitRow):
    organization_id: int
    name: str


class ProfitTopups(BaseModel):
    count: int
    wallet_paise: int
    gst_paise: int
    collected_paise: int
    est_gateway_fee_paise: int


class UnpricedService(BaseModel):
    service: str
    calls: int


class ProfitReportOut(BaseModel):
    since: datetime
    until: datetime
    totals: ProfitTotals
    daily: list[ProfitDay]
    customers: list[ProfitCustomer]
    topups: ProfitTopups
    cost_by_service_paise: dict[str, int]
    unpriced: list[UnpricedService]
    gateway_fee_bps: int


class PlatformKeySourceOut(BaseModel):
    uuid: str
    name: str
    provider: str
    configured_credentials: list[str]


class PlatformKeySharedOut(BaseModel):
    source_connection_uuid: str
    connection_uuid: str
    name: str
    provider: str
    is_active: bool
    created_at: datetime | None = None


class PlatformKeysOut(BaseModel):
    platform_pays_providers: bool | None = None
    shared: list[PlatformKeySharedOut]


class ShareKeysIn(BaseModel):
    connection_uuids: list[str] = Field(min_length=1, max_length=20)
    copy_default_setup: bool = True


class ShareKeysOut(BaseModel):
    shared: int
    default_setup_uuid: str | None = None


class PlatformPaysIn(BaseModel):
    platform_pays_providers: bool
