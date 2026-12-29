"""INR prepaid wallet billing (fork, add-only).

How it works:

* A workspace with a billing account has a wallet balance in paise and a
  plan (rupees per minute, per-second or per-minute rounding).
* A background sweep (every minute) finds finished calls of billed
  workspaces that have no charge yet and charges each exactly once
  (a unique run id in the ledger makes this idempotent).
* When the balance reaches zero the workspace is paused by setting Dograh's
  own per-workspace concurrent call limit to 0, so every call path (phone,
  web, API, campaigns) refuses new calls. A top-up restores the limit the
  workspace had before. Calls already in progress are never cut.
* Top-ups go through Razorpay. GST is added on top of the wallet amount and
  a tax invoice is issued for every paid top-up.

Workspaces without a billing account are never touched.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import math
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import httpx
from loguru import logger

from api.db import db_client
from api.db.yvos_client import yvos_db
from api.enums import OrganizationConfigurationKey, WorkflowRunMode
from api.services.yvos import config, costs, suspension

CALL_LIMIT_KEY = OrganizationConfigurationKey.CONCURRENT_CALL_LIMIT.value
UNBILLED_MODES = (WorkflowRunMode.TEXTCHAT.value,)


class BillingError(Exception):
    """A request that cannot be done; the message is safe to show."""


# ---------------------------------------------------------------------- #
# Money helpers
# ---------------------------------------------------------------------- #
def rupees(paise: int | None) -> str:
    value = (paise or 0) / 100
    sign = "-" if value < 0 else ""
    return f"{sign}₹{abs(value):,.2f}"


def compute_charge(duration_seconds: float | None, plan) -> tuple[int, int]:
    """Return (billed_seconds, amount_paise) for one call on a plan."""
    if not duration_seconds or duration_seconds <= 0:
        return 0, 0
    increment = max(1, int(plan.billing_increment_seconds or 1))
    billed = int(math.ceil(float(duration_seconds) / increment) * increment)
    amount = int(math.ceil(billed * int(plan.price_per_minute_paise) / 60))
    return billed, amount


def customer_plan(plan, account):
    """The plan as this customer pays it: with their own price, if they have one."""
    own = getattr(account, "own_price_paise", None)
    if plan is None or own is None:
        return plan
    return SimpleNamespace(
        id=plan.id,
        name=plan.name,
        description=plan.description,
        price_per_minute_paise=own,
        billing_increment_seconds=plan.billing_increment_seconds,
        is_default=plan.is_default,
        is_active=plan.is_active,
    )


def split_gst(taxable_paise: int, buyer_state: str | None) -> dict[str, int]:
    """GST on an amount: CGST+SGST inside the seller's state, else IGST."""
    gst = int(round(taxable_paise * config.gst_rate_bps() / 10000))
    seller_state = (config.seller().get("state_code") or "").strip()
    intra = not buyer_state or not seller_state or buyer_state == seller_state
    if intra:
        cgst = gst // 2
        return {
            "cgst_paise": cgst,
            "sgst_paise": gst - cgst,
            "igst_paise": 0,
            "gst_paise": gst,
        }
    return {"cgst_paise": 0, "sgst_paise": 0, "igst_paise": gst, "gst_paise": gst}


def _duration_seconds(usage_info: dict) -> float | None:
    try:
        value = float((usage_info or {}).get("call_duration_seconds"))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _format_duration(seconds: int) -> str:
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}m {secs:02d}s"


# ---------------------------------------------------------------------- #
# Accounts
# ---------------------------------------------------------------------- #
async def enable_billing(
    organization_id: int,
    plan_id: int | None = None,
    opening_credit_paise: int | None = None,
    actor_user_id: int | None = None,
):
    plan = await (yvos_db.get_plan(plan_id) if plan_id else yvos_db.get_default_plan())
    if plan is None:
        raise BillingError("Create a price plan first (Admin, Price plans).")
    account = await yvos_db.create_billing_account(
        organization_id,
        plan.id,
        opening_credit_paise
        if opening_credit_paise is not None
        else config.opening_credit_paise(),
        created_by=actor_user_id,
    )
    await enforce_balance(organization_id)
    return account


async def auto_enable_new_workspaces() -> int:
    """Give a wallet to every workspace created since YVOS_BILLING_AUTO_SINCE."""
    if not config.billing_auto_enabled():
        return 0
    plan = await yvos_db.get_default_plan()
    if plan is None:
        return 0
    since = config.billing_auto_since()
    created = 0
    for org_id in await yvos_db.list_unbilled_org_ids(created_since=since):
        await yvos_db.create_billing_account(
            org_id, plan.id, config.opening_credit_paise()
        )
        await enforce_balance(org_id)
        created += 1
    return created


async def _pause(organization_id: int) -> None:
    account = await yvos_db.get_billing_account(organization_id)
    if account is None or account.paused:
        return
    if await suspension.is_suspended(organization_id):
        # An admin suspension already holds the limit at 0 and keeps the
        # original value; just record the wallet pause.
        await yvos_db.update_billing_account(
            organization_id,
            paused=True,
            paused_at=datetime.now(UTC),
            saved_call_limit=suspension.SUSPENSION_HOLDS,
        )
        logger.info(f"[yvos billing] paused org {organization_id}: wallet empty")
        return
    existing = await db_client.get_configuration(organization_id, CALL_LIMIT_KEY)
    saved = (
        {"present": True, "value": existing.value}
        if existing is not None
        else {"present": False}
    )
    await yvos_db.update_billing_account(
        organization_id,
        paused=True,
        paused_at=datetime.now(UTC),
        saved_call_limit=saved,
    )
    await db_client.upsert_configuration(organization_id, CALL_LIMIT_KEY, {"value": 0})
    logger.info(f"[yvos billing] paused org {organization_id}: wallet empty")


async def _resume(organization_id: int) -> None:
    account = await yvos_db.get_billing_account(organization_id)
    if account is None or not account.paused:
        return
    saved = account.saved_call_limit or {"present": False}
    if await suspension.is_suspended(organization_id):
        # Calls stay blocked by the suspension. Hand it the original value
        # unless it already has it.
        if not saved.get("suspension_holds"):
            await yvos_db.upsert_org_settings(
                organization_id, suspend_saved_call_limit=saved
            )
    elif saved.get("present"):
        await db_client.upsert_configuration(
            organization_id, CALL_LIMIT_KEY, saved.get("value")
        )
    else:
        await db_client.delete_configuration(organization_id, CALL_LIMIT_KEY)
    await yvos_db.update_billing_account(
        organization_id, paused=False, paused_at=None, saved_call_limit=None
    )
    logger.info(f"[yvos billing] resumed org {organization_id}")


async def enforce_balance(organization_id: int) -> None:
    """Pause at zero or below, resume above zero."""
    account = await yvos_db.get_billing_account(organization_id)
    if account is None:
        return
    if account.balance_paise <= 0 and not account.paused:
        await _pause(organization_id)
    elif account.balance_paise > 0 and account.paused:
        await _resume(organization_id)


async def adjust_balance(
    organization_id: int,
    amount_paise: int,
    note: str,
    actor_user_id: int | None,
):
    if amount_paise == 0:
        raise BillingError("Amount must not be zero.")
    result = await yvos_db.apply_ledger_entry(
        organization_id,
        "adjustment",
        amount_paise,
        description=note or "Manual adjustment",
        created_by=actor_user_id,
    )
    if result is None:
        raise BillingError("Billing is not on for this workspace.")
    await enforce_balance(organization_id)
    return result


# ---------------------------------------------------------------------- #
# Charging finished calls
# ---------------------------------------------------------------------- #
def provider_cost(
    run: dict[str, Any], account, rates: list[costs.Rate] | None
) -> tuple[int | None, dict | None]:
    """What the platform paid its providers for this call.

    Zero when the customer brings all their own keys; None (unknown) if the
    rate card could not be read, so a bad rate never blocks charging.
    """
    if account is not None and not getattr(account, "platform_pays_providers", True):
        return 0, {"lines": [], "own_keys": True}
    if rates is None:
        return None, None
    return costs.run_cost(run.get("usage_info"), run.get("mode"), rates)


async def _load_rates() -> list[costs.Rate] | None:
    try:
        return [costs.Rate.from_row(r) for r in await yvos_db.list_rates(True)]
    except Exception as exc:  # costs are reporting only: never block charging
        logger.error(f"[yvos billing] could not read provider rates: {exc}")
        return None


async def charge_run(
    run: dict[str, Any],
    plans_by_org: dict[int, Any],
    rates: list[costs.Rate] | None = None,
    accounts_by_org: dict[int, Any] | None = None,
) -> bool:
    org_id = run["organization_id"]
    accounts_by_org = {} if accounts_by_org is None else accounts_by_org
    plan = plans_by_org.get(org_id)
    account = accounts_by_org.get(org_id)
    if plan is None or account is None:
        account = await yvos_db.get_billing_account(org_id)
        if account is None:
            return False
        accounts_by_org[org_id] = account
        if plan is None:
            plan = customer_plan(await yvos_db.get_plan(account.plan_id), account)
            plans_by_org[org_id] = plan
    billed, amount = compute_charge(_duration_seconds(run["usage_info"]), plan)
    cost_paise, cost_detail = provider_cost(run, account, rates)
    result = await yvos_db.apply_ledger_entry(
        org_id,
        "call",
        -amount,
        workflow_run_id=run["workflow_run_id"],
        billed_seconds=billed,
        description=f"Call #{run['workflow_run_id']} ({_format_duration(billed)})",
        cost_paise=cost_paise,
        cost_detail=cost_detail,
    )
    return result is not None


async def sweep(_ctx=None, limit: int = 500) -> dict[str, int]:
    """ARQ cron entry point: create wallets, charge calls, enforce balances."""
    created = await auto_enable_new_workspaces()
    runs = await yvos_db.find_unbilled_runs(limit=limit, exclude_modes=UNBILLED_MODES)
    plans: dict[int, Any] = {}
    accounts: dict[int, Any] = {}
    rates = await _load_rates() if runs else None
    touched: set[int] = set()
    charged = 0
    for run in runs:
        try:
            if await charge_run(run, plans, rates, accounts):
                charged += 1
                touched.add(run["organization_id"])
        except Exception as exc:  # one bad row must not block the rest
            logger.error(
                f"[yvos billing] could not charge run {run['workflow_run_id']}: {exc}"
            )
    for org_id in touched:
        await enforce_balance(org_id)
    if created or charged:
        logger.info(f"[yvos billing] sweep: {created} wallets, {charged} calls charged")
    try:
        from api.services.yvos import platform_keys

        keys_shared = await platform_keys.auto_share_new_workspaces()
        synced = await platform_keys.sync_all()
    except Exception as exc:  # a key refresh must never stop billing
        logger.error(f"[yvos billing] platform key sync failed: {exc}")
        keys_shared = synced = 0
    return {
        "accounts_created": created,
        "calls_charged": charged,
        "keys_shared": keys_shared,
        "keys_synced": synced,
    }


# ---------------------------------------------------------------------- #
# Razorpay
# ---------------------------------------------------------------------- #
def _razorpay_auth_header() -> str:
    token = f"{config.razorpay_key_id()}:{config.razorpay_key_secret()}"
    return "Basic " + base64.b64encode(token.encode()).decode()


async def _razorpay_create_order(total_paise: int, receipt: str, notes: dict) -> dict:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            "https://api.razorpay.com/v1/orders",
            headers={"Authorization": _razorpay_auth_header()},
            json={
                "amount": total_paise,
                "currency": "INR",
                "receipt": receipt,
                "notes": notes,
            },
        )
    if response.status_code >= 400:
        logger.error(f"[yvos billing] Razorpay order failed: {response.text[:300]}")
        raise BillingError("Payment could not be started. Please try again.")
    return response.json()


async def create_topup_order(
    organization_id: int, amount_paise: int, actor_user_id: int | None
) -> dict[str, Any]:
    if not config.razorpay_configured():
        raise BillingError("Online payments are not set up yet.")
    if amount_paise < config.min_topup_paise():
        raise BillingError(
            f"The smallest top-up is {rupees(config.min_topup_paise())}."
        )
    account = await yvos_db.get_billing_account(organization_id)
    if account is None:
        raise BillingError("Billing is not on for this workspace.")
    gst = split_gst(amount_paise, account.state_code)
    total = amount_paise + gst["gst_paise"]
    receipt = f"org{organization_id}-{int(datetime.now(UTC).timestamp())}"
    rp = await _razorpay_create_order(
        total,
        receipt,
        {"organization_id": str(organization_id), "wallet_paise": str(amount_paise)},
    )
    order = await yvos_db.create_order(
        organization_id=organization_id,
        razorpay_order_id=rp["id"],
        amount_paise=amount_paise,
        gst_paise=gst["gst_paise"],
        total_paise=total,
        status="created",
        created_by=actor_user_id,
    )
    return {
        "key_id": config.razorpay_key_id(),
        "razorpay_order_id": order.razorpay_order_id,
        "amount_paise": order.amount_paise,
        "gst_paise": order.gst_paise,
        "total_paise": order.total_paise,
        "currency": "INR",
        "name": config.seller()["name"],
        "prefill_email": account.billing_email,
        "prefill_name": account.billing_name,
    }


def _hmac_hex(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify_checkout_signature(order_id: str, payment_id: str, signature: str) -> bool:
    secret = config.razorpay_key_secret()
    if not secret:
        return False
    expected = _hmac_hex(secret, f"{order_id}|{payment_id}".encode())
    return hmac.compare_digest(expected, signature or "")


def verify_webhook_signature(raw_body: bytes, signature: str) -> bool:
    secret = config.razorpay_webhook_secret()
    if not secret:
        return False
    return hmac.compare_digest(_hmac_hex(secret, raw_body), signature or "")


async def _invoice_fields(order) -> dict[str, Any]:
    account = await yvos_db.get_billing_account(order.organization_id)
    gst = split_gst(order.amount_paise, account.state_code if account else None)
    seller = config.seller()
    buyer = {
        "organization_id": order.organization_id,
        "name": (account.billing_name if account else None) or "",
        "email": (account.billing_email if account else None) or "",
        "gstin": (account.gstin if account else None) or "",
        "address": (account.billing_address if account else None) or "",
        "state_code": (account.state_code if account else None) or "",
    }
    return {
        "taxable_paise": order.amount_paise,
        "cgst_paise": gst["cgst_paise"],
        "sgst_paise": gst["sgst_paise"],
        "igst_paise": gst["igst_paise"],
        "total_paise": order.amount_paise + gst["gst_paise"],
        "seller": seller,
        "buyer": buyer,
        "lines": [
            {
                "description": "Voice AI calling credits (prepaid wallet top-up)",
                "sac": seller.get("sac"),
                "quantity": 1,
                "amount_paise": order.amount_paise,
            }
        ],
    }


def financial_year(moment: datetime) -> str:
    start = moment.year if moment.month >= 4 else moment.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


async def settle_paid_order(razorpay_order_id: str, razorpay_payment_id: str):
    order = await yvos_db.get_order(razorpay_order_id)
    if order is None:
        raise BillingError("Unknown order.")
    fields = await _invoice_fields(order)
    prefix = f"{config.invoice_series()}/{financial_year(datetime.now(UTC))}"
    order, invoice, newly = await yvos_db.settle_order(
        razorpay_order_id, razorpay_payment_id, fields, prefix
    )
    if newly:
        await enforce_balance(order.organization_id)
        logger.info(
            f"[yvos billing] org {order.organization_id} topped up "
            f"{rupees(order.amount_paise)} (invoice {invoice.number})"
        )
    return order, invoice


async def confirm_checkout(
    organization_id: int, order_id: str, payment_id: str, signature: str
):
    order = await yvos_db.get_order(order_id, organization_id=organization_id)
    if order is None:
        raise BillingError("Unknown order.")
    if not verify_checkout_signature(order_id, payment_id, signature):
        raise BillingError("Payment could not be verified.")
    return await settle_paid_order(order_id, payment_id)


async def handle_webhook(raw_body: bytes, signature: str, event: dict) -> str:
    if not verify_webhook_signature(raw_body, signature):
        raise BillingError("Bad signature.")
    name = event.get("event")
    payload = event.get("payload") or {}
    payment = (payload.get("payment") or {}).get("entity") or {}
    order_id = payment.get("order_id") or (
        ((payload.get("order") or {}).get("entity") or {}).get("id")
    )
    if name not in ("payment.captured", "order.paid") or not order_id:
        return "ignored"
    if await yvos_db.get_order(order_id) is None:
        return "ignored"
    await settle_paid_order(order_id, payment.get("id") or f"order:{order_id}")
    return "settled"
