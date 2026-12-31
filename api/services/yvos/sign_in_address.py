"""Which address may a person use the platform on (fork, add-only).

A white-label customer's address is a panel of its own:

* on it, only members of that customer's workspace and of workspaces that
  signed up there get in;
* on our address, people who belong only to such workspaces are sent to
  theirs. The customer's own team may use both, so a problem with their
  domain never locks them out. While a customer's address does not open, or
  their white label is off, nobody is sent there.

A person's data never depends on this: an account opens only its own
workspaces wherever it is used. The dashboard asks when a session starts and
whenever a page is loaded. Platform admins looking at a customer with "Log in
as" are let through.
"""

from __future__ import annotations

from dataclasses import dataclass

from api.db import db_client
from api.db.yvos_client import yvos_db
from api.services.yvos import brand_signup, branding

NOT_HERE = "There is no account for this email on this address."


@dataclass(frozen=True)
class Answer:
    allowed: bool
    detail: str | None = None
    sign_in_at: str | None = None


async def _elsewhere(organization_id: int) -> tuple[str, str] | None:
    """(name, address) of the white-label customer whose panel this workspace
    belongs to. None when it may be used on our address."""
    owner_id = await brand_signup.brand_owner_of(organization_id)
    if owner_id is None:
        return None
    settings = await yvos_db.get_org_settings(owner_id)
    if settings is None or not settings.white_label_enabled:
        return None
    domain = settings.custom_domain
    if (
        not domain
        or domain in branding.our_hosts()
        or not await branding._opens_dashboard(domain)
    ):
        return None
    name = (settings.branding or {}).get("brand_name") or domain
    return name, f"https://{domain}"


async def check(user, host: str | None) -> Answer:
    """May this person use the platform here? Also moves them to a workspace
    that belongs to this address when they had another one open."""
    owner_id, _ = await brand_signup.brand_owner_for_host(host)
    if owner_id is None and user.is_superuser:
        return Answer(True)
    ids = [m.organization_id for m in await db_client.list_user_memberships(user.id)]
    theirs = None
    here = []
    for organization_id in ids:
        if owner_id is not None:
            if organization_id == owner_id or (
                await brand_signup.brand_owner_of(organization_id) == owner_id
            ):
                here.append(organization_id)
        elif found := await _elsewhere(organization_id):
            theirs = theirs or found
        else:
            here.append(organization_id)

    if not here:
        if owner_id is not None:
            return Answer(False, NOT_HERE)
        if theirs is None:  # in no workspace at all
            return Answer(True)
        name, address = theirs
        return Answer(
            False, f"This account belongs to {name}. Sign in at {address}", address
        )
    if user.selected_organization_id not in here:
        await db_client.update_user_selected_organization(user.id, here[0])
        user.selected_organization_id = here[0]
    return Answer(True)


async def keep_with_panel(new_id: int, made_from: int | None) -> None:
    """A workspace made inside a customer's panel stays in that panel."""
    if made_from is None:
        return
    owner_id = await brand_signup.brand_owner_of(made_from)
    if owner_id is None:
        settings = await yvos_db.get_org_settings(made_from)
        if settings and settings.white_label_enabled and settings.custom_domain:
            owner_id = made_from
    if owner_id is not None:
        await brand_signup.remember_safely(new_id, owner_id)
