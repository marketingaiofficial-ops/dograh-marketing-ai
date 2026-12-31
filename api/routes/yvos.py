"""YourVoiceOS SaaS add-on endpoints (fork, add-only).

Workspace routes live under ``/yvos``; platform-admin routes under
``/yvos/admin`` (superusers only); unauthenticated routes are under ``/public/yvos`` and protect themselves:
branding lookup by domain (only public display fields of workspaces with
white-label on), password reset (an emailed one-time token) and the Razorpay
webhook (HMAC signature).
"""

from __future__ import annotations

import csv
import io
import json
import os
from collections import Counter
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from functools import lru_cache
from importlib import resources
from typing import Annotated, Iterable, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, StreamingResponse

from api.db import db_client
from api.db.models import UserModel
from api.db.yvos_access_client import yvos_access_db
from api.db.yvos_client import yvos_db
from api.enums import WORKFLOW_RUN_MODES_BY_CHANNEL
from api.routes import auth
from api.routes.yvos_admin_access import router as admin_access_router
from api.routes.yvos_audit import MAX_EXPORT_ROWS, _cell
from api.routes.yvos_google import admin_router as admin_google_router
from api.routes.yvos_google import public_router as public_google_router
from api.schemas.auth import AuthResponse, SignupRequest
from api.schemas.yvos import (
    AdjustIn,
    BillingAccountOut,
    BillingProfileIn,
    BrandAccountOut,
    BrandingIn,
    BrandingOut,
    BrandSignupIn,
    ChangePlanIn,
    CustomerOut,
    CustomerTermsIn,
    DomainCheckOut,
    EnableBillingIn,
    InvoiceOut,
    LedgerEntryOut,
    LedgerPage,
    LoginAsOut,
    PasswordResetAvailableOut,
    PasswordResetConfirmIn,
    PasswordResetRequestIn,
    PeriodCalls,
    PlanIn,
    PlanOut,
    PlatformCallOut,
    PlatformCallPage,
    PlatformInvoiceOut,
    PlatformInvoicePage,
    PlatformKeySharedOut,
    PlatformKeySourceOut,
    PlatformKeysOut,
    PlatformOverviewOut,
    PlatformPaysIn,
    PlatformUserOut,
    PlatformUserPage,
    ProfitReportOut,
    ProviderRateIn,
    ProviderRateOut,
    ShareKeysIn,
    ShareKeysOut,
    SignInAddressIn,
    SignInAddressOut,
    SuspendIn,
    SystemCheck,
    SystemStatusOut,
    TopupConfirmIn,
    TopupConfirmOut,
    TopupIn,
    TopupOrderOut,
    UsageSummary,
    WhiteLabelCustomerOut,
    WhiteLabelIn,
    WorkspaceDetailOut,
)
from api.services import team_invite_email
from api.services.auth.depends import (
    get_superuser,
    get_workspace_user,
    require_local_auth,
)
from api.services.authz.context import AuthContext, get_auth_context, require
from api.services.authz.permissions import Perm
from api.services.yvos import (
    account_emails,
    billing,
    brand_signup,
    branding,
    call_limits,
    config,
    costs,
    data_deletion,
    login_as,
    platform_keys,
    sign_in_address,
    suspension,
)
from api.services.yvos.audit import record_platform_export
from api.services.yvos.invoices import render_invoice_html

router = APIRouter(prefix="/yvos", tags=["yourvoiceos"])
admin_router = APIRouter(prefix="/yvos/admin", tags=["yourvoiceos-admin"])
admin_router.include_router(admin_access_router)
admin_router.include_router(admin_google_router)
public_router = APIRouter(prefix="/public/yvos", tags=["yourvoiceos-public"])
public_router.include_router(public_google_router)


def _plan_out(plan) -> PlanOut | None:
    if plan is None:
        return None
    return PlanOut(
        id=plan.id,
        name=plan.name,
        description=plan.description,
        price_per_minute_paise=plan.price_per_minute_paise,
        billing_increment_seconds=plan.billing_increment_seconds,
        is_default=bool(plan.is_default),
        is_active=bool(plan.is_active),
    )


@lru_cache(maxsize=1)
def _zone_aliases() -> dict[str, str]:
    """Old zone names and what they are called now (Asia/Calcutta ->
    Asia/Kolkata). Chrome in India still sends the old one, and the database
    image only knows the new ones."""
    data = resources.files("tzdata.zoneinfo").joinpath("tzdata.zi").read_text()
    links = (line.split() for line in data.splitlines() if line.startswith("L "))
    return {parts[2]: parts[1] for parts in links}


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(_zone_aliases().get(name, name))
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise HTTPException(status_code=400, detail="Unknown timezone")


def _month_start(tz: ZoneInfo | None = None) -> datetime:
    now = datetime.now(tz or UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _no_api_key(request: Request, what: str) -> None:
    if request.headers.get("X-API-Key"):
        raise HTTPException(status_code=403, detail=f"Sign in to {what}.")


def _check_plan(body: PlanIn) -> None:
    if body.is_default and not body.is_active:
        raise HTTPException(
            status_code=400,
            detail="The default plan must be active: new workspaces use it.",
        )


def _billing_error(exc: billing.BillingError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


async def _account_out(
    organization_id: int, month: datetime | None = None
) -> BillingAccountOut:
    account = await yvos_db.get_billing_account(organization_id)
    if account is None:
        return BillingAccountOut(enabled=False)
    plan = billing.customer_plan(await yvos_db.get_plan(account.plan_id), account)
    usage = await yvos_db.usage_summary(organization_id, month or _month_start())
    return BillingAccountOut(
        enabled=True,
        balance_paise=int(account.balance_paise),
        low_balance_paise=int(account.low_balance_paise),
        paused=bool(account.paused),
        plan=_plan_out(plan),
        billing_name=account.billing_name,
        billing_email=account.billing_email,
        gstin=account.gstin,
        billing_address=account.billing_address,
        state_code=account.state_code,
        usage_this_month=UsageSummary(**usage),
        online_payments=config.razorpay_configured(),
        min_topup_paise=config.min_topup_paise(),
        gst_rate_bps=config.gst_rate_bps(),
    )


def _ledger_out(entry) -> LedgerEntryOut:
    return LedgerEntryOut(
        id=entry.id,
        kind=entry.kind,
        amount_paise=int(entry.amount_paise),
        balance_after_paise=int(entry.balance_after_paise),
        workflow_run_id=entry.workflow_run_id,
        billed_seconds=entry.billed_seconds,
        description=entry.description,
        created_at=entry.created_at,
    )


def _invoice_out(inv) -> InvoiceOut:
    return InvoiceOut(
        id=inv.id,
        number=inv.number,
        issued_at=inv.issued_at,
        taxable_paise=int(inv.taxable_paise),
        cgst_paise=int(inv.cgst_paise),
        sgst_paise=int(inv.sgst_paise),
        igst_paise=int(inv.igst_paise),
        total_paise=int(inv.total_paise),
    )


# ====================================================================== #
# Billing (workspace)
# ====================================================================== #
@router.get("/billing/account", response_model=BillingAccountOut)
async def get_billing_account(
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.BILLING_READ)),
) -> BillingAccountOut:
    return await _account_out(context.organization_id)


@router.put("/billing/profile", response_model=BillingAccountOut)
async def update_billing_profile(
    body: BillingProfileIn,
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> BillingAccountOut:
    if await yvos_db.get_billing_account(context.organization_id) is None:
        raise HTTPException(
            status_code=404, detail="Billing is not on for this workspace."
        )
    fields = body.model_dump(exclude_unset=True)
    if fields.get("gstin"):
        fields["gstin"] = fields["gstin"].strip().upper()
        if len(fields["gstin"]) != 15:
            raise HTTPException(status_code=400, detail="GSTIN must be 15 characters.")
        fields.setdefault("state_code", fields["gstin"][:2])
    if fields.get("state_code") and not fields["state_code"].isdigit():
        raise HTTPException(
            status_code=400, detail="State code must be 2 digits, e.g. 27."
        )
    await yvos_db.update_billing_account(context.organization_id, **fields)
    return await _account_out(context.organization_id)


@router.get("/billing/ledger", response_model=LedgerPage)
async def get_ledger(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.BILLING_READ)),
) -> LedgerPage:
    rows, total = await yvos_db.list_ledger(context.organization_id, limit, offset)
    return LedgerPage(entries=[_ledger_out(r) for r in rows], total=total)


@router.get("/billing/plans", response_model=list[PlanOut])
async def list_public_plans(
    _user: UserModel = Depends(require()),
) -> list[PlanOut]:
    return [_plan_out(p) for p in await yvos_db.list_plans(active_only=True)]


@router.post("/billing/topup", response_model=TopupOrderOut)
async def start_topup(
    body: TopupIn,
    context: AuthContext = Depends(get_auth_context),
    user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> TopupOrderOut:
    try:
        order = await billing.create_topup_order(
            context.organization_id, body.amount_paise, user.id
        )
    except billing.BillingError as exc:
        raise _billing_error(exc)
    return TopupOrderOut(**order)


@router.post("/billing/topup/confirm", response_model=TopupConfirmOut)
async def confirm_topup(
    body: TopupConfirmIn,
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> TopupConfirmOut:
    try:
        _order, invoice = await billing.confirm_checkout(
            context.organization_id,
            body.razorpay_order_id,
            body.razorpay_payment_id,
            body.razorpay_signature,
        )
    except billing.BillingError as exc:
        raise _billing_error(exc)
    account = await yvos_db.get_billing_account(context.organization_id)
    return TopupConfirmOut(
        balance_paise=int(account.balance_paise),
        invoice=_invoice_out(invoice) if invoice else None,
    )


@router.get("/billing/invoices", response_model=list[InvoiceOut])
async def list_invoices(
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.BILLING_READ)),
) -> list[InvoiceOut]:
    return [
        _invoice_out(i) for i in await yvos_db.list_invoices(context.organization_id)
    ]


@router.get("/billing/invoices/{invoice_id}", response_class=HTMLResponse)
async def get_invoice_html(
    invoice_id: int,
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.BILLING_READ)),
) -> HTMLResponse:
    inv = await yvos_db.get_invoice(invoice_id, context.organization_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return HTMLResponse(render_invoice_html(inv))


# ====================================================================== #
# Data deletion
# ====================================================================== #
@router.delete("/calls/{workflow_run_id}")
async def delete_call(
    workflow_run_id: int,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> dict:
    _no_api_key(request, "delete calls")
    try:
        return await data_deletion.delete_call(
            context.organization_id, workflow_run_id, user.id
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Call not found.")
    except data_deletion.DeletionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


# ====================================================================== #
# White-label branding (only after a platform admin turned it on)
# ====================================================================== #
@router.get("/branding", response_model=BrandingOut)
async def get_branding(
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require()),
) -> BrandingOut:
    return BrandingOut(**await branding.shown_branding(context.organization_id))


@router.put("/branding", response_model=BrandingOut)
async def put_branding(
    body: BrandingIn,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> BrandingOut:
    _no_api_key(request, "change branding")
    try:
        return BrandingOut(
            **await branding.save_branding(context.organization_id, body.model_dump())
        )
    except branding.WhiteLabelNotEnabled as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except branding.BrandingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/branding/signups", response_model=list[BrandAccountOut])
async def branding_signups(
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> list[BrandAccountOut]:
    """Who signed up on this white-label customer's own address."""
    if not await branding.is_enabled(context.organization_id):
        return []
    return [
        BrandAccountOut(**a)
        for a in await brand_signup.accounts_under(context.organization_id)
    ]


@router.get("/branding/domain-check", response_model=DomainCheckOut)
async def check_branding_domain(
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> DomainCheckOut:
    """Whether this workspace's own domain opens the dashboard yet."""
    try:
        return DomainCheckOut(**await branding.check_domain(context.organization_id))
    except branding.WhiteLabelNotEnabled as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except branding.BrandingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/sign-in-address", response_model=SignInAddressOut)
async def check_sign_in_address(
    body: SignInAddressIn,
    request: Request,
    user: UserModel = Depends(get_workspace_user),
) -> SignInAddressOut:
    """Asked by the dashboard itself: may this person use it on this address?"""
    _no_api_key(request, "open the dashboard")
    if login_as.is_login_as(request.headers.get("Authorization")):
        return SignInAddressOut(allowed=True)
    answer = await sign_in_address.check(user, body.host)
    return SignInAddressOut(**asdict(answer))


# ====================================================================== #
# Public (no sign-in)
# ====================================================================== #
@public_router.get("/branding", response_model=BrandingOut)
async def public_branding(
    host: str | None = Query(None, max_length=253),
    request: Request = None,
) -> BrandingOut:
    lookup = host or (request.headers.get("host") if request else None)
    return BrandingOut(**await branding.public_branding_for_host(lookup))


@public_router.post(
    "/signup",
    response_model=AuthResponse,
    dependencies=[Depends(require_local_auth)],
)
async def brand_signup_here(body: BrandSignupIn) -> AuthResponse:
    """The normal sign-up, which also remembers whose sign-up page it was."""
    owner_id, allowed = await brand_signup.brand_owner_for_host(body.host)
    if not allowed:
        raise HTTPException(status_code=403, detail="Signup is disabled")
    made = await auth.signup(
        SignupRequest(**body.model_dump(include=set(SignupRequest.model_fields)))
    )
    if owner_id is not None:
        await brand_signup.remember_safely(made.user.organization_id, owner_id)
    return made


# Password reset by email (local sign-in only). Public: the emailed one-time
# token is the credential; requests never reveal whether an email exists.
@public_router.get(
    "/password-reset",
    response_model=PasswordResetAvailableOut,
    dependencies=[Depends(require_local_auth)],
)
async def password_reset_available() -> PasswordResetAvailableOut:
    return PasswordResetAvailableOut(available=account_emails.reset_available())


@public_router.post(
    "/password-reset/request", dependencies=[Depends(require_local_auth)]
)
async def password_reset_request(body: PasswordResetRequestIn) -> dict:
    try:
        await account_emails.request_reset(body.email)
    except account_emails.ResetError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "detail": "If that email has an account, a reset link is on its way. "
        "It works for 30 minutes."
    }


@public_router.get(
    "/password-reset/check",
    response_model=PasswordResetAvailableOut,
    dependencies=[Depends(require_local_auth)],
)
async def password_reset_check(
    token: str = Query(..., max_length=200),
) -> PasswordResetAvailableOut:
    return PasswordResetAvailableOut(available=await account_emails.check_reset(token))


@public_router.post(
    "/password-reset/confirm", dependencies=[Depends(require_local_auth)]
)
async def password_reset_confirm(body: PasswordResetConfirmIn) -> dict:
    try:
        await account_emails.confirm_reset(body.token, body.password)
    except account_emails.ResetError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"detail": "Password changed. Sign in with your new password."}


@public_router.post("/razorpay/webhook")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: Annotated[str | None, Header()] = None,
) -> dict:
    raw = await request.body()
    try:
        event = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON.")
    try:
        status = await billing.handle_webhook(raw, x_razorpay_signature or "", event)
    except billing.BillingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"status": status}


# ====================================================================== #
# Platform admin (superusers)
# ====================================================================== #
@admin_router.get("/customers", response_model=list[CustomerOut])
async def admin_list_customers(
    timezone: str = Query("UTC", description="IANA time zone for days and months"),
    _user: UserModel = Depends(get_superuser),
) -> list[CustomerOut]:
    invited = await yvos_access_db.invited_owners()
    under = await brand_signup.brand_owners()
    return [
        CustomerOut(
            **c,
            signed_up_under=under.get(c["organization_id"]),
            invited_owner_email=(
                None
                if c["owner_email"]
                else invited.get(c["organization_id"], (None,))[0]
            ),
        )
        for c in await yvos_db.list_customers(
            _month_start(_zone(timezone)), exclude_modes=billing.UNBILLED_MODES
        )
    ]


@admin_router.get("/white-label/customers", response_model=list[WhiteLabelCustomerOut])
async def admin_white_label_customers(
    timezone: str = Query("UTC", description="IANA time zone for days and months"),
    user: UserModel = Depends(get_superuser),
) -> list[WhiteLabelCustomerOut]:
    """Customers with white label on: their brand, use, plan and invoices."""
    brands = await yvos_db.white_label_customers()
    everyone = await admin_list_customers(timezone, user)
    signups = Counter(c.signed_up_under for c in everyone if not c.deleted)
    out = []
    for c in everyone:
        extra = brands.get(c.organization_id)
        if extra is None or c.deleted:
            continue
        saved = extra.pop("branding")
        out.append(
            WhiteLabelCustomerOut(
                **c.model_dump(),
                signups=signups[c.organization_id],
                **extra,
                **{
                    k: saved[k]
                    for k in (
                        "brand_name",
                        "logo_url",
                        "primary_color",
                        "support_email",
                        "hide_powered_by",
                    )
                    if saved.get(k) is not None
                },
            )
        )
    return out


@admin_router.get(
    "/customers/{organization_id}/domain-check", response_model=DomainCheckOut
)
async def admin_check_domain(
    organization_id: int, _user: UserModel = Depends(get_superuser)
) -> DomainCheckOut:
    """Whether this customer's own domain opens the dashboard yet."""
    try:
        return DomainCheckOut(**await branding.check_domain(organization_id))
    except branding.BrandingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@admin_router.get("/invoices", response_model=PlatformInvoicePage)
async def admin_invoices(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    organization_id: int | None = Query(None, description="Only this customer"),
    white_label: bool = Query(False, description="Only white-label customers"),
    _user: UserModel = Depends(get_superuser),
) -> PlatformInvoicePage:
    rows, total = await yvos_db.list_platform_invoices(
        limit, offset, organization_id=organization_id, white_label=white_label
    )
    return PlatformInvoicePage(
        invoices=[
            PlatformInvoiceOut(
                **_invoice_out(inv).model_dump(),
                organization_id=inv.organization_id,
                organization_name=name,
            )
            for inv, name in rows
        ],
        total=total,
        online_payments=config.razorpay_configured(),
    )


@admin_router.get("/plans", response_model=list[PlanOut])
async def admin_list_plans(_user: UserModel = Depends(get_superuser)) -> list[PlanOut]:
    return [_plan_out(p) for p in await yvos_db.list_plans()]


@admin_router.post("/plans", response_model=PlanOut)
async def admin_create_plan(
    body: PlanIn, _user: UserModel = Depends(get_superuser)
) -> PlanOut:
    _check_plan(body)
    return _plan_out(await yvos_db.save_plan(None, **body.model_dump()))


@admin_router.put("/plans/{plan_id}", response_model=PlanOut)
async def admin_update_plan(
    plan_id: int, body: PlanIn, _user: UserModel = Depends(get_superuser)
) -> PlanOut:
    _check_plan(body)
    try:
        return _plan_out(await yvos_db.save_plan(plan_id, **body.model_dump()))
    except LookupError:
        raise HTTPException(status_code=404, detail="Plan not found.")


@admin_router.post(
    "/customers/{organization_id}/billing", response_model=BillingAccountOut
)
async def admin_enable_billing(
    organization_id: int,
    body: EnableBillingIn,
    user: UserModel = Depends(get_superuser),
) -> BillingAccountOut:
    try:
        await billing.enable_billing(
            organization_id, body.plan_id, body.opening_credit_paise, user.id
        )
    except billing.BillingError as exc:
        raise _billing_error(exc)
    return await _account_out(organization_id)


@admin_router.put("/customers/{organization_id}/plan", response_model=BillingAccountOut)
async def admin_change_plan(
    organization_id: int, body: ChangePlanIn, _user: UserModel = Depends(get_superuser)
) -> BillingAccountOut:
    if await yvos_db.get_plan(body.plan_id) is None:
        raise HTTPException(status_code=404, detail="Plan not found.")
    if (
        await yvos_db.update_billing_account(organization_id, plan_id=body.plan_id)
        is None
    ):
        raise HTTPException(
            status_code=404, detail="Billing is not on for this workspace."
        )
    return await _account_out(organization_id)


@admin_router.put(
    "/customers/{organization_id}/terms", response_model=WorkspaceDetailOut
)
async def admin_set_customer_terms(
    organization_id: int,
    body: CustomerTermsIn,
    _user: UserModel = Depends(get_superuser),
) -> WorkspaceDetailOut:
    """This customer's own price per minute and number of calls at once."""
    organization = await db_client.get_organization_by_id(organization_id)
    if organization is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    account = await yvos_db.get_billing_account(organization_id)
    if account is None and body.own_price_paise is not None:
        raise HTTPException(
            status_code=409, detail="Turn on billing first, then set a price."
        )
    if account is not None:
        await yvos_db.update_billing_account(
            organization_id, own_price_paise=body.own_price_paise
        )
    await call_limits.set_limit(organization_id, body.call_limit)
    return await _workspace_detail_out(organization_id)


@admin_router.post(
    "/customers/{organization_id}/adjust", response_model=BillingAccountOut
)
async def admin_adjust_balance(
    organization_id: int, body: AdjustIn, user: UserModel = Depends(get_superuser)
) -> BillingAccountOut:
    try:
        await billing.adjust_balance(
            organization_id, body.amount_paise, body.note, user.id
        )
    except billing.BillingError as exc:
        raise _billing_error(exc)
    return await _account_out(organization_id)


@admin_router.get("/customers/{organization_id}/ledger", response_model=LedgerPage)
async def admin_customer_ledger(
    organization_id: int,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _user: UserModel = Depends(get_superuser),
) -> LedgerPage:
    rows, total = await yvos_db.list_ledger(organization_id, limit, offset)
    return LedgerPage(entries=[_ledger_out(r) for r in rows], total=total)


@admin_router.get(
    "/customers/{organization_id}/invoices", response_model=list[InvoiceOut]
)
async def admin_customer_invoices(
    organization_id: int, _user: UserModel = Depends(get_superuser)
) -> list[InvoiceOut]:
    return [_invoice_out(i) for i in await yvos_db.list_invoices(organization_id)]


@admin_router.get("/invoices/{invoice_id}", response_class=HTMLResponse)
async def admin_invoice_html(
    invoice_id: int, _user: UserModel = Depends(get_superuser)
) -> HTMLResponse:
    inv = await yvos_db.get_invoice(invoice_id, None)
    if inv is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return HTMLResponse(render_invoice_html(inv))


@admin_router.post("/billing/sweep")
async def admin_run_sweep(_user: UserModel = Depends(get_superuser)) -> dict:
    """Charge finished calls now instead of waiting for the next minute."""
    return await billing.sweep()


# ====================================================================== #
# Platform admin panel (superusers)
# ====================================================================== #
async def _live_calls(organization_id: int | None = None) -> int | None:
    """Live calls from Redis; None when Redis can't answer."""
    from api.services.call_concurrency import call_concurrency

    try:
        if organization_id is None:
            return await call_concurrency.get_fleet_active_calls()
        return await call_concurrency.get_org_active_calls(organization_id)
    except Exception:
        return None


@admin_router.get("/overview", response_model=PlatformOverviewOut)
async def admin_overview(
    timezone: str = Query("UTC", description="IANA time zone for days and months"),
    _user: UserModel = Depends(get_superuser),
) -> PlatformOverviewOut:
    tz = _zone(timezone)
    now = datetime.now(tz)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    data = await yvos_db.platform_overview(
        today=today,
        week=today - timedelta(days=6),
        month=_month_start(tz),
        days_back=today - timedelta(days=29),
        exclude_modes=billing.UNBILLED_MODES,
        tz_name=tz.key,
    )
    calls = data.pop("calls")
    # One entry per day for the last 30 days, zero where there were no calls.
    by_day = {}
    for d in data["daily"]:
        key = d["day"].date() if isinstance(d["day"], datetime) else d["day"]
        by_day[str(key)[:10]] = d
    data["daily"] = [
        {
            "day": key,
            "calls": by_day.get(key, {}).get("calls", 0),
            "seconds": by_day.get(key, {}).get("seconds", 0),
        }
        for key in (
            (today - timedelta(days=offset)).date().isoformat()
            for offset in range(29, -1, -1)
        )
    ]
    return PlatformOverviewOut(
        **data,
        live_calls=await _live_calls(),
        calls_today=PeriodCalls(**calls["today"]),
        calls_week=PeriodCalls(**calls["week"]),
        calls_month=PeriodCalls(**calls["month"]),
    )


@admin_router.get("/users", response_model=PlatformUserPage)
async def admin_users(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    search: str | None = Query(None, max_length=200),
    organization_id: int | None = Query(None, description="Only this customer's users"),
    role: str | None = Query(None, max_length=32),
    status: Literal["admins", "blocked"] | None = Query(None),
    white_label: bool = Query(False, description="Only users of white-label customers"),
    _user: UserModel = Depends(get_superuser),
) -> PlatformUserPage:
    users, total = await yvos_db.list_platform_users(
        limit,
        offset,
        search,
        organization_id=organization_id,
        role=role,
        status=status,
        white_label=white_label,
    )
    return PlatformUserPage(users=[PlatformUserOut(**u) for u in users], total=total)


def _call_filters(
    organization_id: int | None = Query(None, description="Only this customer"),
    channel: Literal["telephony", "web", "chat"] | None = Query(None),
    search: str | None = Query(None, max_length=100),
    start: date | None = Query(None, description="First day, YYYY-MM-DD"),
    end: date | None = Query(None, description="Last day, YYYY-MM-DD"),
    timezone: str = Query("UTC", description="IANA time zone for days and months"),
) -> dict:
    tz = _zone(timezone)
    if start and end and end < start:
        raise HTTPException(status_code=400, detail="End date is before start date.")
    try:
        since = datetime.combine(start, time.min, tz) if start else None
        until = datetime.combine(end + timedelta(days=1), time.min, tz) if end else None
    except OverflowError:
        raise HTTPException(status_code=400, detail="That date is out of range.")
    return {
        "organization_id": organization_id,
        "modes": WORKFLOW_RUN_MODES_BY_CHANNEL[channel] if channel else None,
        "search": search,
        "since": since,
        "until": until,
    }


@admin_router.get("/calls", response_model=PlatformCallPage)
async def admin_calls(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    filters: dict = Depends(_call_filters),
    _user: UserModel = Depends(get_superuser),
) -> PlatformCallPage:
    """Every call and chat on the platform, newest first."""
    calls, total = await yvos_db.list_platform_calls(limit, offset, **filters)
    return PlatformCallPage(calls=[PlatformCallOut(**c) for c in calls], total=total)


def _csv(name: str, header: list[str], rows: Iterable[Iterable]) -> StreamingResponse:
    out = io.StringIO()
    out.write("\ufeff")  # So Excel reads names in Indian languages correctly.
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows(
        # Numbers stay numbers, so a negative balance can be added up.
        [_cell(v) if isinstance(v, str) else v for v in row]
        for row in rows
    )
    return StreamingResponse(
        iter([out.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}.csv"',
            "Cache-Control": "no-store",
        },
    )


def _amount(paise: int | None) -> Decimal | None:
    return None if paise is None else Decimal(paise).scaleb(-2)


def _local(at: datetime | None, zone: ZoneInfo) -> str:
    return at.astimezone(zone).strftime("%Y-%m-%d %H:%M:%S") if at else ""


@admin_router.get("/calls.csv", response_class=StreamingResponse)
async def admin_calls_csv(
    filters: dict = Depends(_call_filters),
    timezone: str = Query("UTC", description="IANA time zone for days and months"),
    user: UserModel = Depends(get_superuser),
) -> StreamingResponse:
    """The filtered calls as a spreadsheet file, newest first."""
    calls, _ = await yvos_db.list_platform_calls(MAX_EXPORT_ROWS, 0, **filters)
    await record_platform_export(user, "Calls", len(calls))
    zone = _zone(timezone)
    return _csv(
        "calls",
        [
            "Call ID",
            "Date & time",
            "Customer",
            "Agent",
            "Channel",
            "Direction",
            "Phone number",
            "Seconds",
            "Outcome",
            "Charged (INR)",
        ],
        (
            (
                c["id"],
                _local(c["created_at"], zone),
                c["organization_name"] or c["organization_id"],
                c["agent"],
                c["mode"],
                c["call_type"],
                c["phone_number"],
                c["seconds"],
                c["outcome"],
                _amount(c["charged_paise"]),
            )
            for c in calls
        ),
    )


@admin_router.get("/customers.csv", response_class=StreamingResponse)
async def admin_customers_csv(
    timezone: str = Query("UTC", description="IANA time zone for days and months"),
    user: UserModel = Depends(get_superuser),
) -> StreamingResponse:
    """Every customer with this month's use, as a spreadsheet file."""
    customers = await admin_list_customers(timezone, user)
    await record_platform_export(user, "Customers", len(customers))
    zone = _zone(timezone)

    def status(c: CustomerOut) -> str:
        if c.deleted:
            return "Deleted"
        if c.suspended:
            return "Suspended"
        return "Paused: wallet empty" if c.paused else "Active"

    return _csv(
        "customers",
        [
            "ID",
            "Workspace",
            "Owner",
            "Since",
            "Status",
            "Members",
            "Plan",
            "Own price per minute (INR)",
            "Balance (INR)",
            "Calls this month",
            "Minutes this month",
            "Charged this month (INR)",
            "Last call",
        ],
        (
            (
                c.organization_id,
                c.name,
                c.owner_email,
                _local(c.created_at, zone),
                status(c),
                c.members,
                c.plan_name,
                _amount(c.own_price_paise),
                _amount(c.balance_paise),
                c.calls_this_period,
                round(c.seconds_this_period / 60, 1),
                _amount(c.spent_paise_this_period),
                _local(c.last_call_at, zone),
            )
            for c in customers
        ),
    )


@admin_router.post("/users/{user_id}/login-as", response_model=LoginAsOut)
async def admin_login_as(
    user_id: int, admin: UserModel = Depends(get_superuser)
) -> LoginAsOut:
    """Open a 2-hour session as this user (local sign-in only; logged)."""
    try:
        return LoginAsOut(**await login_as.login_as(admin, user_id))
    except login_as.LoginAsError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail)


@admin_router.get("/customers/{organization_id}", response_model=WorkspaceDetailOut)
async def admin_workspace_detail(
    organization_id: int,
    timezone: str = Query("UTC", description="IANA time zone for days and months"),
    _user: UserModel = Depends(get_superuser),
) -> WorkspaceDetailOut:
    return await _workspace_detail_out(organization_id, _month_start(_zone(timezone)))


async def _workspace_detail_out(
    organization_id: int, month: datetime | None = None
) -> WorkspaceDetailOut:
    month = month or _month_start()
    detail = await yvos_db.workspace_detail(
        organization_id, month, exclude_modes=billing.UNBILLED_MODES
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    settings = await yvos_db.get_org_settings(organization_id)
    has_owner = any(m["role"] == "owner" for m in detail["members"])
    invited = (await yvos_access_db.invited_owners(organization_id)).get(
        organization_id, (None, None)
    )
    account = await yvos_db.get_billing_account(organization_id)
    return WorkspaceDetailOut(
        **detail,
        own_price_paise=account.own_price_paise if account else None,
        call_limit=await call_limits.get(organization_id),
        default_call_limit=call_limits.DEFAULT,
        invited_owner_email=None if has_owner else invited[0],
        owner_invite_expires_at=None if has_owner else invited[1],
        live_calls=await _live_calls(organization_id),
        suspended=bool(settings and settings.suspended_at),
        suspended_at=settings.suspended_at if settings else None,
        suspended_reason=settings.suspended_reason if settings else None,
        billing=await _account_out(organization_id, month),
        branding=BrandingOut(**await branding.get_branding(organization_id)),
    )


@admin_router.post(
    "/customers/{organization_id}/suspend", response_model=WorkspaceDetailOut
)
async def admin_suspend_workspace(
    organization_id: int, body: SuspendIn, user: UserModel = Depends(get_superuser)
) -> WorkspaceDetailOut:
    try:
        await suspension.suspend(organization_id, body.reason.strip(), user.id)
    except suspension.SuspensionError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return await _workspace_detail_out(organization_id)


@admin_router.post(
    "/customers/{organization_id}/unsuspend", response_model=WorkspaceDetailOut
)
async def admin_unsuspend_workspace(
    organization_id: int, user: UserModel = Depends(get_superuser)
) -> WorkspaceDetailOut:
    await suspension.unsuspend(organization_id)
    return await _workspace_detail_out(organization_id)


@admin_router.put(
    "/customers/{organization_id}/white-label", response_model=WorkspaceDetailOut
)
async def admin_set_white_label(
    organization_id: int, body: WhiteLabelIn, user: UserModel = Depends(get_superuser)
) -> WorkspaceDetailOut:
    """Turn white-label on or off for one workspace (a paid extra)."""
    if await yvos_db.workspace_detail(organization_id, _month_start()) is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    await branding.set_enabled(organization_id, body.enabled)
    return await _workspace_detail_out(organization_id)


async def _worker_running() -> bool:
    """The worker renews this key itself; it expires when the worker stops."""
    import redis.asyncio as aioredis
    from arq.constants import default_queue_name, health_check_key_suffix

    from api.constants import REDIS_URL

    try:
        async with aioredis.from_url(
            REDIS_URL, socket_timeout=3, socket_connect_timeout=3
        ) as client:
            return bool(
                await client.exists(default_queue_name + health_check_key_suffix)
            )
    except Exception:
        return False


@admin_router.get("/system", response_model=SystemStatusOut)
async def admin_system(_user: UserModel = Depends(get_superuser)) -> SystemStatusOut:
    from api.constants import APP_VERSION, DEPLOYMENT_MODE

    checks: list[SystemCheck] = []
    try:
        await yvos_db.ping()
        checks.append(SystemCheck(name="Database", ok=True))
    except Exception as exc:  # pragma: no cover - depends on infra
        checks.append(SystemCheck(name="Database", ok=False, detail=type(exc).__name__))
    live = await _live_calls()
    checks.append(
        SystemCheck(
            name="Redis (live calls)",
            ok=live is not None,
            detail=f"{live} live calls" if live is not None else "not reachable",
        )
    )
    worker = await _worker_running()
    checks.append(
        SystemCheck(
            name="Background worker (billing, emails)",
            ok=bool(worker),
            detail="Seen in the last hour"
            if worker
            else "Not running: calls are not charged and emails are not sent",
        )
    )
    mail = team_invite_email.email_enabled()
    checks.append(
        SystemCheck(
            name="Email sending",
            ok=mail,
            detail="Set up"
            if mail
            else "Not set up: invites and password resets are not emailed",
        )
    )
    locked = bool(os.getenv("YVOS_SECRETS_KEY"))
    checks.append(
        SystemCheck(
            name="Saved keys are encrypted",
            ok=locked,
            detail="On" if locked else "Off: YVOS_SECRETS_KEY is not set",
        )
    )
    return SystemStatusOut(
        version=APP_VERSION,
        deployment_mode=DEPLOYMENT_MODE,
        checks=checks,
        online_payments=config.razorpay_configured(),
        billing_seller_configured=bool(config.seller().get("gstin")),
    )


# ====================================================================== #
# Provider costs, profit and platform keys (superusers)
# ====================================================================== #
def _opt_float(value) -> float | None:
    return float(value) if value is not None else None


def _rate_out(row) -> ProviderRateOut:
    return ProviderRateOut(
        id=row.id,
        kind=row.kind,
        match=row.match,
        label=row.label,
        unit=costs.UNITS.get(row.kind, ""),
        price_in_paise=float(row.price_in_paise or 0),
        price_out_paise=(
            float(row.price_out_paise) if row.price_out_paise is not None else None
        ),
        price_audio_in_paise=_opt_float(getattr(row, "price_audio_in_paise", None)),
        price_audio_out_paise=_opt_float(getattr(row, "price_audio_out_paise", None)),
        is_active=bool(row.is_active),
    )


@admin_router.get("/rates", response_model=list[ProviderRateOut])
async def admin_list_rates(
    _user: UserModel = Depends(get_superuser),
) -> list[ProviderRateOut]:
    return [_rate_out(r) for r in await yvos_db.list_rates()]


@admin_router.post("/rates", response_model=ProviderRateOut)
async def admin_create_rate(
    body: ProviderRateIn, _user: UserModel = Depends(get_superuser)
) -> ProviderRateOut:
    try:
        return _rate_out(await yvos_db.save_rate(None, **body.model_dump()))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@admin_router.put("/rates/{rate_id}", response_model=ProviderRateOut)
async def admin_update_rate(
    rate_id: int, body: ProviderRateIn, _user: UserModel = Depends(get_superuser)
) -> ProviderRateOut:
    try:
        return _rate_out(await yvos_db.save_rate(rate_id, **body.model_dump()))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@admin_router.delete("/rates/{rate_id}")
async def admin_delete_rate(
    rate_id: int, _user: UserModel = Depends(get_superuser)
) -> dict:
    if not await yvos_db.delete_rate(rate_id):
        raise HTTPException(status_code=404, detail="Rate not found.")
    return {"deleted": True}


@admin_router.get("/profit", response_model=ProfitReportOut)
async def admin_profit(
    days: int = Query(30, ge=1, le=366),
    timezone: str = Query("UTC", description="IANA time zone for days and months"),
    _user: UserModel = Depends(get_superuser),
) -> ProfitReportOut:
    tz = _zone(timezone)
    until = datetime.now(tz)
    since = (until - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    report = await yvos_db.profit_report(
        since, until + timedelta(seconds=1), tz_name=tz.key
    )
    fee_bps = config.gateway_fee_bps()
    report["topups"]["est_gateway_fee_paise"] = int(
        round(report["topups"]["collected_paise"] * fee_bps / 10000)
    )
    return ProfitReportOut(since=since, until=until, gateway_fee_bps=fee_bps, **report)


@admin_router.get("/platform-keys/sources", response_model=list[PlatformKeySourceOut])
async def admin_platform_key_sources(
    user: UserModel = Depends(get_superuser),
) -> list[PlatformKeySourceOut]:
    """Provider connections in the admin's own selected workspace."""
    if not user.selected_organization_id:
        return []
    return [
        PlatformKeySourceOut(**s)
        for s in await platform_keys.list_sources(user.selected_organization_id)
    ]


async def _platform_keys_out(organization_id: int) -> PlatformKeysOut:
    account = await yvos_db.get_billing_account(organization_id)
    return PlatformKeysOut(
        platform_pays_providers=(
            bool(account.platform_pays_providers) if account is not None else None
        ),
        shared=[
            PlatformKeySharedOut(**s)
            for s in await platform_keys.list_shared(organization_id)
        ],
    )


@admin_router.get(
    "/customers/{organization_id}/platform-keys", response_model=PlatformKeysOut
)
async def admin_customer_platform_keys(
    organization_id: int, _user: UserModel = Depends(get_superuser)
) -> PlatformKeysOut:
    return await _platform_keys_out(organization_id)


@admin_router.post(
    "/customers/{organization_id}/platform-keys", response_model=ShareKeysOut
)
async def admin_share_platform_keys(
    organization_id: int, body: ShareKeysIn, user: UserModel = Depends(get_superuser)
) -> ShareKeysOut:
    if not user.selected_organization_id:
        raise HTTPException(status_code=400, detail="Select your own workspace first.")
    try:
        result = await platform_keys.share(
            user.selected_organization_id,
            organization_id,
            body.connection_uuids,
            copy_default_setup=body.copy_default_setup,
            actor_user_id=user.id,
        )
    except platform_keys.PlatformKeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return ShareKeysOut(**result)


@admin_router.delete("/customers/{organization_id}/platform-keys/{source_uuid}")
async def admin_unshare_platform_key(
    organization_id: int, source_uuid: str, _user: UserModel = Depends(get_superuser)
) -> dict:
    try:
        await platform_keys.unshare(organization_id, source_uuid)
    except platform_keys.PlatformKeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"removed": True}


@admin_router.put(
    "/customers/{organization_id}/provider-costs", response_model=PlatformKeysOut
)
async def admin_set_platform_pays(
    organization_id: int,
    body: PlatformPaysIn,
    _user: UserModel = Depends(get_superuser),
) -> PlatformKeysOut:
    if (
        await yvos_db.update_billing_account(
            organization_id, platform_pays_providers=body.platform_pays_providers
        )
        is None
    ):
        raise HTTPException(
            status_code=404, detail="Billing is not on for this workspace."
        )
    return await _platform_keys_out(organization_id)
