"""ARQ cron job for the YourVoiceOS wallet (fork, add-only).

Runs every minute. Charges finished calls of billed workspaces and pauses or
resumes them by balance. Does nothing for workspaces without a wallet.
"""

from api.services.yvos.billing import sweep


async def yvos_billing_sweep(ctx) -> dict:
    return await sweep(ctx)


async def yvos_account_emails(ctx) -> dict:
    """Welcome emails and new-sign-up alerts (no-op without SMTP)."""
    from api.services.yvos.account_emails import sweep as email_sweep

    return await email_sweep()
