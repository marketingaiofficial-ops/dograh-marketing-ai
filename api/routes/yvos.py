"""YourVoiceOS SaaS add-on endpoints (fork, add-only).

Workspace routes live under ``/yvos``; platform-admin routes under
``/yvos/admin`` (superusers only); the two unauthenticated routes (branding
lookup by domain, Razorpay webhook) under ``/public/yvos`` and protect
themselves (only public display fields / Razorpay's HMAC signature).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from api.db.models import UserModel
from api.db.yvos_client import yvos_db
from api.schemas.yvos import (
    AdjustIn,
    ApiKeyScopeIn,
    ApiKeyScopesOut,
    BillingAccountOut,
    BillingProfileIn,
    BrandingIn,
    BrandingOut,
    ChangePlanIn,
    CustomerOut,
    DeletionLogOut,
    EnableBillingIn,
    EraseWorkspaceIn,
    InvoiceOut,
    LedgerEntryOut,
    LedgerPage,
    PlanIn,
    PlanOut,
    TopupConfirmIn,
    TopupConfirmOut,
    TopupIn,
    TopupOrderOut,
    UsageSummary,
    WebhookSigningOut,
)
from api.services.auth.depends import get_superuser
from api.services.authz.context import AuthContext, get_auth_context, require
from api.services.authz.permissions import Perm
from api.services.yvos import (
    api_key_scopes,
    billing,
    branding,
    config,
    data_deletion,
    webhook_signing,
)
from api.services.yvos.invoices import render_invoice_html

router = APIRouter(prefix="/yvos", tags=["yourvoiceos"])
admin_router = APIRouter(prefix="/yvos/admin", tags=["yourvoiceos-admin"])
public_router = APIRouter(prefix="/public/yvos", tags=["yourvoiceos-public"])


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


def _month_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _no_api_key(request: Request, what: str) -> None:
    if request.headers.get("X-API-Key"):
        raise HTTPException(status_code=403, detail=f"Sign in to {what}.")


def _billing_error(exc: billing.BillingError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


async def _account_out(organization_id: int) -> BillingAccountOut:
    account = await yvos_db.get_billing_account(organization_id)
    if account is None:
        return BillingAccountOut(enabled=False)
    plan = await yvos_db.get_plan(account.plan_id)
    usage = await yvos_db.usage_summary(organization_id, _month_start())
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
# Webhook signing
# ====================================================================== #
def _signing_out(secret: str | None) -> WebhookSigningOut:
    return WebhookSigningOut(
        enabled=bool(secret),
        secret=secret,
        timestamp_header=webhook_signing.TIMESTAMP_HEADER,
        signature_header=webhook_signing.SIGNATURE_HEADER,
    )


@router.get("/webhook-signing", response_model=WebhookSigningOut)
async def get_webhook_signing(
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> WebhookSigningOut:
    settings = await yvos_db.get_org_settings(context.organization_id)
    return _signing_out(settings.webhook_signing_secret if settings else None)


@router.post("/webhook-signing", response_model=WebhookSigningOut)
async def enable_or_rotate_webhook_signing(
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> WebhookSigningOut:
    """Turn signing on, or replace the secret if it is already on."""
    _no_api_key(request, "change webhook signing")
    secret = webhook_signing.generate_secret()
    await yvos_db.upsert_org_settings(
        context.organization_id, webhook_signing_secret=secret
    )
    return _signing_out(secret)


@router.delete("/webhook-signing", response_model=WebhookSigningOut)
async def disable_webhook_signing(
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> WebhookSigningOut:
    _no_api_key(request, "change webhook signing")
    await yvos_db.upsert_org_settings(
        context.organization_id, webhook_signing_secret=None
    )
    return _signing_out(None)


# ====================================================================== #
# API key limits
# ====================================================================== #
@router.get("/api-key-scopes", response_model=ApiKeyScopesOut)
async def get_api_key_scopes(
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.API_KEYS_MANAGE)),
) -> ApiKeyScopesOut:
    return ApiKeyScopesOut(
        scopable_permissions=[p.value for p in api_key_scopes.SCOPABLE_PERMISSIONS],
        presets={k: [p.value for p in v] for k, v in api_key_scopes.PRESETS.items()},
        scopes=await yvos_db.list_api_key_scopes(context.organization_id),
        enforced=api_key_scopes.enforced(),
    )


@router.put("/api-keys/{api_key_id}/scope", response_model=ApiKeyScopesOut)
async def set_api_key_scope(
    api_key_id: int,
    body: ApiKeyScopeIn,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    user: UserModel = Depends(require(Perm.API_KEYS_MANAGE)),
) -> ApiKeyScopesOut:
    _no_api_key(request, "change what an API key can do")
    key = await yvos_db.get_api_key_in_org(api_key_id, context.organization_id)
    if key is None:
        raise HTTPException(status_code=404, detail="API key not found.")
    permissions = None
    if body.permissions is not None:
        try:
            permissions = api_key_scopes.normalize(body.permissions)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if not permissions:
            raise HTTPException(
                status_code=400, detail="Pick at least one action, or remove the limit."
            )
    await yvos_db.set_api_key_scope(api_key_id, permissions)
    return await get_api_key_scopes(context, user)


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


@router.post("/workspace/erase")
async def erase_workspace(
    body: EraseWorkspaceIn,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
    user: UserModel = Depends(require(Perm.ORG_OWNERSHIP)),
) -> dict:
    """Erase all agents, calls, recordings, files, credentials, numbers and
    API keys of this workspace. Members, billing ledger and invoices stay."""
    _no_api_key(request, "erase a workspace")
    if body.organization_id != context.organization_id:
        raise HTTPException(
            status_code=409,
            detail="Your selected workspace changed. Reload and try again.",
        )
    if body.confirmation.strip() != "ERASE":
        raise HTTPException(status_code=400, detail="Type ERASE to confirm.")
    try:
        return await data_deletion.erase_workspace(context.organization_id, user.id)
    except data_deletion.DeletionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/deletion-log", response_model=list[DeletionLogOut])
async def get_deletion_log(
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> list[DeletionLogOut]:
    return [
        DeletionLogOut(
            id=r.id,
            kind=r.kind,
            target=r.target,
            actor_user_id=r.actor_user_id,
            details=r.details or {},
            created_at=r.created_at,
        )
        for r in await yvos_db.list_deletion_log(context.organization_id)
    ]


# ====================================================================== #
# Branding
# ====================================================================== #
@router.get("/branding", response_model=BrandingOut)
async def get_branding(
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require()),
) -> BrandingOut:
    return BrandingOut(**await branding.get_branding(context.organization_id))


@router.put("/branding", response_model=BrandingOut)
async def put_branding(
    body: BrandingIn,
    context: AuthContext = Depends(get_auth_context),
    _user: UserModel = Depends(require(Perm.ORG_MANAGE)),
) -> BrandingOut:
    try:
        return BrandingOut(
            **await branding.save_branding(context.organization_id, body.model_dump())
        )
    except branding.BrandingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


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
    _user: UserModel = Depends(get_superuser),
) -> list[CustomerOut]:
    return [CustomerOut(**c) for c in await yvos_db.list_customers(_month_start())]


@admin_router.get("/plans", response_model=list[PlanOut])
async def admin_list_plans(_user: UserModel = Depends(get_superuser)) -> list[PlanOut]:
    return [_plan_out(p) for p in await yvos_db.list_plans()]


@admin_router.post("/plans", response_model=PlanOut)
async def admin_create_plan(
    body: PlanIn, _user: UserModel = Depends(get_superuser)
) -> PlanOut:
    return _plan_out(await yvos_db.save_plan(None, **body.model_dump()))


@admin_router.put("/plans/{plan_id}", response_model=PlanOut)
async def admin_update_plan(
    plan_id: int, body: PlanIn, _user: UserModel = Depends(get_superuser)
) -> PlanOut:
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
