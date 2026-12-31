"""Sign-up on a white-label customer's own address (fork, add-only).

Somebody who signs up there gets their own separate workspace, exactly like on
our address: the white-label customer cannot open it. We only remember whose
sign-up page they used, so they keep seeing that brand, on our address too.
"""

from __future__ import annotations

from typing import Any

from loguru import logger

from api.db import db_client
from api.db.yvos_client import yvos_db

# Row in organization_configurations: {"organization_id": <the brand's workspace>}
KEY = "YVOS_SIGNED_UP_UNDER"


async def brand_owner_for_host(host: str | None) -> tuple[int | None, bool]:
    """(workspace whose brand this address shows, may people sign up there)."""
    from api.services.yvos import branding

    domain = (host or "").split(":")[0].strip().lower().rstrip(".")
    if not domain or domain in branding.our_hosts():
        return None, True
    settings = await yvos_db.get_org_settings_by_domain(domain)
    if settings is None or not settings.white_label_enabled:
        return None, True
    allowed = (settings.branding or {}).get("allow_signup", True)
    return settings.organization_id, bool(allowed)


async def remember(organization_id: int, brand_owner_id: int) -> None:
    await db_client.upsert_configuration(
        organization_id, KEY, {"organization_id": brand_owner_id}
    )


async def remember_safely(organization_id: int, brand_owner_id: int) -> None:
    """After a sign-up: the account exists by now, so this never fails it."""
    try:
        await remember(organization_id, brand_owner_id)
    except Exception as exc:  # noqa: BLE001
        logger.error(
            "Workspace {} signed up under {}, not saved: {}",
            organization_id,
            brand_owner_id,
            exc,
        )


async def brand_owner_of(organization_id: int) -> int | None:
    value = await db_client.get_configuration_value(organization_id, KEY)
    owner = value.get("organization_id") if isinstance(value, dict) else None
    return owner if isinstance(owner, int) and owner != organization_id else None


async def brand_owners() -> dict[int, int]:
    """{workspace: the workspace whose sign-up page it came from}."""
    return {
        row["organization_id"]: row["value"]["organization_id"]
        for row in await db_client.get_all_configurations_by_key(KEY)
        if isinstance(row["value"], dict)
        and isinstance(row["value"].get("organization_id"), int)
    }


async def accounts_under(organization_id: int) -> list[dict[str, Any]]:
    """Workspaces that signed up on this customer's page, newest first."""
    ids = [
        org for org, owner in (await brand_owners()).items() if owner == organization_id
    ]
    return await yvos_db.accounts_with_owner(ids) if ids else []
