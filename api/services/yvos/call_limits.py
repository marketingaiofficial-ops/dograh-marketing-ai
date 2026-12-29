"""How many calls one customer may have at once (YourVoiceOS fork, add-only).

Uses the workspace's existing ``CONCURRENT_CALL_LIMIT`` setting, which every
call path already honours; without one the platform default applies. An empty
wallet or a suspension holds that setting at 0 and keeps the real value to put
back later, so while calls are blocked a new limit goes into the kept value:
changing the limit must never unblock calls.
"""

from __future__ import annotations

from api.constants import DEFAULT_ORG_CONCURRENCY_LIMIT
from api.db import db_client
from api.db.yvos_client import yvos_db
from api.services.yvos.suspension import CALL_LIMIT_KEY, restore_limit

DEFAULT = int(DEFAULT_ORG_CONCURRENCY_LIMIT)
MAX = 1000


async def _kept(organization_id: int) -> tuple[str | None, dict]:
    """Who keeps the real value while calls are blocked, and that value."""
    account = await yvos_db.get_billing_account(organization_id)
    if account is not None and account.paused:
        saved = account.saved_call_limit or {}
        if not saved.get("suspension_holds"):
            return "wallet", saved
    settings = await yvos_db.get_org_settings(organization_id)
    if settings is not None and settings.suspended_at:
        saved = settings.suspend_saved_call_limit or {}
        if not saved.get("billing_holds"):
            return "suspension", saved
    return None, {}


async def _keep(organization_id: int, holder: str, saved: dict) -> None:
    if holder == "wallet":
        await yvos_db.update_billing_account(organization_id, saved_call_limit=saved)
    else:
        await yvos_db.upsert_org_settings(
            organization_id, suspend_saved_call_limit=saved
        )


async def get(organization_id: int) -> int | None:
    """This customer's own limit, or None when the default applies."""
    holder, saved = await _kept(organization_id)
    if holder:
        value = saved.get("value") if saved.get("present") else None
    else:
        row = await db_client.get_configuration(organization_id, CALL_LIMIT_KEY)
        value = row.value if row is not None else None
    if not isinstance(value, dict) or value.get("value") is None:
        return None
    return int(value["value"])


async def set_limit(organization_id: int, limit: int | None) -> None:
    saved = (
        {"present": False}
        if limit is None
        else {"present": True, "value": {"value": limit}}
    )
    holder, _ = await _kept(organization_id)
    if holder is None:
        await restore_limit(organization_id, saved)
        # The wallet may have run empty at this very moment.
        holder, _ = await _kept(organization_id)
        if holder is None:
            return
        await db_client.upsert_configuration(
            organization_id, CALL_LIMIT_KEY, {"value": 0}
        )
    await _keep(organization_id, holder, saved)
