"""Platform provider keys shared with customer workspaces (fork, add-only).

A platform admin keeps the platform's own provider accounts (Sarvam,
Google, ...) as ordinary provider connections in their own workspace. Sharing
one with a customer copies it into the customer's workspace, so Dograh's
normal model resolution runs the customer's calls on the platform key with no
change to Dograh's code. The customer sees the connection's name and which
fields are set, never the key (Dograh's API never returns credential values).

The copy is locked against the customer by ``key_guard``: they cannot edit,
re-point (a changed base URL would send the key elsewhere), archive or
restore it. The billing sweep keeps copies in step when the admin rotates a
key in their own workspace.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from loguru import logger

from api.db import db_client
from api.db.model_connection_client import ModelCatalogConflict, ModelCatalogNotFound
from api.db.yvos_client import yvos_db
from api.services.configuration.model_connections import (
    connection_provider,
    get_default_model_configuration,
)
from api.services.yvos import config, key_guard

SHARED_SUFFIX = " (platform)"
DEFAULT_SETUP_NAME = "Platform voice setup"
ROLES = ("llm", "stt", "tts", "realtime", "embeddings")


class PlatformKeyError(Exception):
    """A request that cannot be done; the message is safe to show."""


async def list_sources(platform_org_id: int) -> list[dict[str, Any]]:
    """Connections in the admin's workspace that can be shared."""
    copies = await yvos_db.platform_connection_uuids()
    rows = await db_client.list_provider_connections(platform_org_id)
    return [
        {
            "uuid": row.uuid,
            "name": row.name,
            "provider": connection_provider(row.provider),
            "configured_credentials": sorted(
                k for k, v in row.credentials.items() if v
            ),
        }
        for row in rows
        if row.uuid not in copies
    ]


async def list_shared(organization_id: int) -> list[dict[str, Any]]:
    out = []
    for link in await yvos_db.list_platform_connections(organization_id):
        copy = await db_client.get_provider_connection(
            organization_id, link.connection_uuid, active_only=False
        )
        out.append(
            {
                "source_connection_uuid": link.source_connection_uuid,
                "connection_uuid": link.connection_uuid,
                "name": copy.name if copy else "(missing)",
                "provider": connection_provider(copy.provider) if copy else "",
                "is_active": bool(copy and copy.is_active),
                "created_at": link.created_at,
            }
        )
    return out


async def _copy_default_setup(
    platform_org_id: int, organization_id: int, mapping: dict[str, str]
) -> str | None:
    """Copy the admin's customer setup (YVOS_PLATFORM_CUSTOMER_SETUP_UUID, else
    their default setup) when every connection it uses was shared, and make
    it the customer's default if they have none."""
    setup_uuid = config.platform_customer_setup_uuid()
    if setup_uuid:
        source = await db_client.get_named_model_configuration(
            platform_org_id, setup_uuid
        )
        if source is None:
            logger.warning(
                f"[yvos keys] customer setup {setup_uuid} not found in org "
                f"{platform_org_id}; no Platform voice setup copied"
            )
            return None
    else:
        source = await get_default_model_configuration(platform_org_id)
    if source is None:
        return None
    setup = deepcopy(source.configuration)
    selections = [setup.get(role) for role in ROLES]
    selections += [
        rule.get("target")
        for rule in (setup.get("llm_fallback") or {}).get("rules", [])
    ]
    for selection in selections:
        if not isinstance(selection, dict):
            continue
        uuid = str(selection.get("provider_connection_uuid") or "")
        if uuid not in mapping:
            logger.warning(
                f"[yvos keys] default setup of org {platform_org_id} uses key "
                f"{uuid or '(none)'} that was not shared with org "
                f"{organization_id}; no Platform voice setup copied"
            )
            return None
        selection["provider_connection_uuid"] = mapping[uuid]
    row = await db_client.create_named_model_configuration(
        organization_id, name=DEFAULT_SETUP_NAME, configuration=setup
    )
    if await get_default_model_configuration(organization_id) is None:
        await db_client.set_default_named_model_configuration(
            organization_id, row.uuid, expected_revision=row.revision
        )
    return row.uuid


async def share(
    platform_org_id: int,
    organization_id: int,
    source_uuids: list[str],
    *,
    copy_default_setup: bool,
    actor_user_id: int | None,
) -> dict[str, Any]:
    if organization_id == platform_org_id:
        raise PlatformKeyError("These keys already belong to this workspace.")
    org = await db_client.get_organization_by_id(organization_id)
    if org is None:
        raise PlatformKeyError("Workspace not found.")
    copies = await yvos_db.platform_connection_uuids()
    mapping: dict[str, str] = {}
    created = 0
    for uuid in dict.fromkeys(str(u) for u in source_uuids):
        if uuid in copies:
            raise PlatformKeyError("A shared copy cannot be shared again.")
        source = await db_client.get_provider_connection(platform_org_id, uuid)
        if source is None:
            raise PlatformKeyError("Connection not found in your workspace.")
        existing = await yvos_db.get_platform_connection(organization_id, uuid)
        if existing is not None:
            mapping[uuid] = existing.connection_uuid
            continue
        copy = await db_client.create_provider_connection(
            organization_id,
            name=(source.name[: 128 - len(SHARED_SUFFIX)] + SHARED_SUFFIX),
            provider=source.provider,
            credentials=deepcopy(source.credentials),
            connection_settings=deepcopy(source.connection_settings),
        )
        await yvos_db.add_platform_connection(
            organization_id=organization_id,
            connection_uuid=copy.uuid,
            source_organization_id=platform_org_id,
            source_connection_uuid=uuid,
            source_revision=source.revision,
            shared_by=actor_user_id,
        )
        mapping[uuid] = copy.uuid
        created += 1
    key_guard.forget()
    setup_uuid = None
    if copy_default_setup and mapping:
        setup_uuid = await _copy_default_setup(
            platform_org_id, organization_id, mapping
        )
    logger.info(
        f"[yvos keys] shared {created} platform key(s) with org {organization_id}"
    )
    return {"shared": created, "default_setup_uuid": setup_uuid}


async def auto_share_new_workspaces() -> int:
    """Give every new customer workspace the platform's keys and voice setup.

    On only when the wallet is automatic (YVOS_BILLING_AUTO_ENABLE) and
    YVOS_PLATFORM_KEYS_ORG_ID names the admin's workspace. Covers workspaces
    created since YVOS_BILLING_AUTO_SINCE that have a wallet paying the
    providers and no platform key yet, so customers run on our keys (and
    the per-minute price) instead of their own or Dograh's credits.
    Returns how many workspaces were set up.
    """
    platform_org_id = config.platform_keys_org_id()
    if not (config.billing_auto_enabled() and platform_org_id):
        return 0
    skip = config.platform_keys_skip_providers()
    sources = [
        s["uuid"]
        for s in await list_sources(platform_org_id)
        if str(s["provider"]).lower() not in skip
    ]
    if not sources:
        return 0
    done = 0
    for org_id in await yvos_db.list_orgs_awaiting_platform_keys(
        config.billing_auto_since(), platform_org_id
    ):
        try:
            await share(
                platform_org_id,
                org_id,
                sources,
                copy_default_setup=True,
                actor_user_id=None,
            )
            done += 1
        except Exception as exc:  # one workspace must not block the rest
            logger.error(f"[yvos keys] auto-share to org {org_id} failed: {exc}")
    return done


async def unshare(organization_id: int, source_uuid: str) -> None:
    link = await yvos_db.get_platform_connection(organization_id, source_uuid)
    if link is None:
        raise PlatformKeyError("This key is not shared with the workspace.")
    try:
        await db_client.archive_provider_connection(
            organization_id, link.connection_uuid
        )
    except ModelCatalogConflict as exc:
        raise PlatformKeyError(
            "The workspace still uses this key in a model setup or agent "
            f"({exc}). Switch it to another key first."
        ) from None
    except ModelCatalogNotFound:
        pass  # already archived
    await yvos_db.remove_platform_connection(link.id)
    key_guard.forget()


async def sync_all() -> int:
    """Copy a rotated key or changed settings from the admin's connection to
    every shared copy. Returns how many copies were updated."""
    updated = 0
    for link in await yvos_db.list_platform_connections():
        source = await db_client.get_provider_connection(
            link.source_organization_id, link.source_connection_uuid
        )
        if source is None or source.revision == link.source_revision:
            continue
        try:
            await db_client.update_provider_connection(
                link.organization_id,
                link.connection_uuid,
                changes={
                    "credentials": deepcopy(source.credentials),
                    "connection_settings": deepcopy(source.connection_settings),
                },
            )
        except ModelCatalogNotFound:
            continue  # the copy was archived by an admin
        await yvos_db.set_platform_connection_revision(link.id, source.revision)
        updated += 1
    if updated:
        logger.info(f"[yvos keys] refreshed {updated} shared key copies")
    return updated
