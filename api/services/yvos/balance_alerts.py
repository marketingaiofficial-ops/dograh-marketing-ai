"""Low-balance and empty-wallet emails to customers (fork, add-only).

Runs after the billing sweep. One email when a wallet drops to its low-balance
level, one more when it is empty and new calls are paused. A top-up above the
level re-arms both. Does nothing without SMTP, and never touches a workspace
that has no wallet.
"""

from __future__ import annotations

from loguru import logger

from api.db.yvos_client import yvos_db
from api.db.yvos_launch_client import EMPTY, yvos_launch_db
from api.services.team_invite_email import email_enabled
from api.services.yvos import billing, branding, config, emails
from api.services.yvos.billing import rupees


def _how_to_top_up() -> str:
    if config.razorpay_configured():
        return "Add money on the Billing page. Credit is available straight away."
    return "Reply to this email and we'll add credit for you."


def low_balance(*, workspace: str, balance_paise: int, minutes: int | None):
    left = f"The wallet of {workspace} has {rupees(balance_paise)} left"
    if minutes:
        left += f", enough for about {minutes} more minutes of calls"
    return emails.Email(
        subject=f"Low balance: {rupees(balance_paise)} left in {workspace}",
        heading="Your balance is running low",
        lines=[
            f"{left}.",
            "When it reaches zero, new calls stop until you add money. "
            "Calls already in progress are never cut.",
            _how_to_top_up(),
        ],
        button_text="Open Billing",
        button_url=emails.app_url("/billing"),
    )


def empty_balance(*, workspace: str, balance_paise: int):
    return emails.Email(
        subject=f"Calls are paused in {workspace}: wallet is empty",
        heading="Your wallet is empty, so new calls are paused",
        lines=[
            f"The balance of {workspace} is {rupees(balance_paise)}. Your agents "
            "will not make or answer new calls until you add money.",
            _how_to_top_up(),
            "Your agents, numbers and settings are untouched, and calls start "
            "again on their own after the top-up.",
        ],
        button_text="Open Billing",
        button_url=emails.app_url("/billing"),
    )


async def _minutes_left(organization_id: int, balance_paise: int) -> int | None:
    account = await yvos_db.get_billing_account(organization_id)
    plan = (
        billing.customer_plan(await yvos_db.get_plan(account.plan_id), account)
        if account
        else None
    )
    if plan is None or not plan.price_per_minute_paise:
        return None
    return int(balance_paise // plan.price_per_minute_paise)


async def _alert(organization_id: int) -> int:
    claim = await yvos_launch_db.claim_balance_alert(organization_id)
    if claim is None:
        return 0
    level, previous, balance = claim
    workspace, recipients = await yvos_launch_db.billing_contacts(organization_id)
    if not recipients:
        return 0
    if level == EMPTY:
        email = empty_balance(workspace=workspace, balance_paise=balance)
    else:
        email = low_balance(
            workspace=workspace,
            balance_paise=balance,
            minutes=await _minutes_left(organization_id, balance),
        )
    email = email.branded(await branding.email_brand(organization_id))
    results = [await emails.notify(address, email) for address in recipients]
    if not any(results):
        await yvos_launch_db.release_balance_alert(organization_id, previous)
    return sum(results)


async def sweep() -> int:
    if not email_enabled():
        return 0
    sent = 0
    for organization_id in await yvos_launch_db.orgs_with_balance_change():
        try:
            sent += await _alert(organization_id)
        except Exception as exc:  # noqa: BLE001 - one workspace must not block others
            logger.error(
                "[yvos billing] balance alert for org {} failed: {}",
                organization_id,
                exc,
            )
    if sent:
        logger.info("[yvos billing] {} balance emails sent", sent)
    return sent
