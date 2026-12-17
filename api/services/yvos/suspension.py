"""Platform admin suspension of a workspace (YourVoiceOS fork, add-only).

A suspended workspace cannot start new calls. Like the empty-wallet pause it
sets the workspace's existing ``CONCURRENT_CALL_LIMIT`` configuration to 0,
which every call path already honours, and restores the previous value when
lifted. The two holds share one saved value so lifting either never lifts the
other:

* only the hold that set the limit to 0 keeps the original value;
* the other records a marker, and takes the value over when the first lifts.
"""

from __future__ import annotations

from datetime import UTC, datetime

from loguru import logger

from api.db import db_client
from api.db.yvos_client import yvos_db
from api.enums import OrganizationConfigurationKey

CALL_LIMIT_KEY = OrganizationConfigurationKey.CONCURRENT_CALL_LIMIT.value
BILLING_HOLDS = {"billing_holds": True}
SUSPENSION_HOLDS = {"suspension_holds": True}


class SuspensionError(Exception):
    pass


async def is_suspended(organization_id: int) -> bool:
    settings = await yvos_db.get_org_settings(organization_id)
    return bool(settings and settings.suspended_at)


async def _saved_limit(organization_id: int) -> dict:
    existing = await db_client.get_configuration(organization_id, CALL_LIMIT_KEY)
    if existing is None:
        return {"present": False}
    return {"present": True, "value": existing.value}


async def restore_limit(organization_id: int, saved: dict | None) -> None:
    saved = saved or {"present": False}
    if saved.get("present"):
        await db_client.upsert_configuration(
            organization_id, CALL_LIMIT_KEY, saved.get("value")
        )
    else:
        await db_client.delete_configuration(organization_id, CALL_LIMIT_KEY)


async def suspend(organization_id: int, reason: str, actor_user_id: int | None) -> None:
    if await db_client.get_organization_by_id(organization_id) is None:
        raise SuspensionError("Workspace not found.")
    if await is_suspended(organization_id):
        return
    account = await yvos_db.get_billing_account(organization_id)
    if account is not None and account.paused:
        saved = BILLING_HOLDS  # the wallet pause already keeps the original
    else:
        saved = await _saved_limit(organization_id)
        await db_client.upsert_configuration(
            organization_id, CALL_LIMIT_KEY, {"value": 0}
        )
    await yvos_db.upsert_org_settings(
        organization_id,
        suspended_at=datetime.now(UTC),
        suspended_reason=reason,
        suspended_by=actor_user_id,
        suspend_saved_call_limit=saved,
    )
    logger.info(f"[yvos] workspace {organization_id} suspended by {actor_user_id}")


async def unsuspend(organization_id: int) -> None:
    settings = await yvos_db.get_org_settings(organization_id)
    if settings is None or settings.suspended_at is None:
        return
    saved = settings.suspend_saved_call_limit or {"present": False}
    account = await yvos_db.get_billing_account(organization_id)
    if account is not None and account.paused:
        # Wallet still empty: calls stay blocked. Hand the original value to
        # the wallet pause unless it already has it.
        if not saved.get("billing_holds"):
            await yvos_db.update_billing_account(
                organization_id, saved_call_limit=saved
            )
    elif not saved.get("billing_holds"):
        await restore_limit(organization_id, saved)
    await yvos_db.upsert_org_settings(
        organization_id,
        suspended_at=None,
        suspended_reason=None,
        suspended_by=None,
        suspend_saved_call_limit=None,
    )
    logger.info(f"[yvos] workspace {organization_id} unsuspended")
