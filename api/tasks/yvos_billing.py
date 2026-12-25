"""ARQ cron job for the YourVoiceOS wallet (fork, add-only).

Runs every minute. Charges finished calls of billed workspaces and pauses or
resumes them by balance, then emails customers whose balance is low or empty.
Does nothing for workspaces without a wallet.
"""

from loguru import logger

from api.services.yvos.billing import sweep


async def yvos_billing_sweep(ctx) -> dict:
    result = await sweep(ctx)
    try:
        from api.services.yvos.balance_alerts import sweep as alert_sweep

        await alert_sweep()
    except Exception as exc:  # noqa: BLE001 - emails must never fail billing
        logger.error("[yvos billing] balance alert sweep failed: {}", exc)
    return result


async def yvos_account_emails(ctx) -> dict:
    """Welcome emails and new-sign-up alerts (no-op without SMTP)."""
    from api.services.yvos.account_emails import sweep as email_sweep

    return await email_sweep()
