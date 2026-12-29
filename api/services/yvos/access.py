"""Platform admins adding customers (YourVoiceOS fork, add-only).

A new customer is a workspace plus its owner. Somebody who already has an
account owns it straight away. Somebody who does not gets an owner invitation,
which uses Dograh's own invitation table and the existing invitation page: the
link is emailed when email is set up, and always given to the admin to send.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from loguru import logger

from api.db import db_client
from api.db.yvos_access_client import OWNER, AccessChangeError, yvos_access_db
from api.services.membership.naming import display_workspace_name
from api.services.team_invite_email import (
    accept_url,
    email_enabled,
    send_invitation_email,
)

INVITATION_LIFETIME = timedelta(days=7)


async def add_customer(admin, name: str, owner_email: str) -> dict:
    owner = await db_client.get_user_by_email(owner_email)
    if owner is not None:
        if await yvos_access_db.is_blocked(owner.id):
            raise AccessChangeError(
                "This person is blocked. Unblock them on the Users page first."
            )
        organization = await db_client.create_organization_with_owner(
            name=name, owner_user_id=owner.id
        )
        if owner.selected_organization_id is None:
            await db_client.update_user_selected_organization(owner.id, organization.id)
        return {
            "organization_id": organization.id,
            "name": name,
            "owner_email": owner.email,
        }
    organization_id = await yvos_access_db.create_workspace_without_owner(name)
    return await _invite(admin, organization_id, name, owner_email)


async def invite_owner(admin, organization_id: int, owner_email: str) -> dict:
    """A new owner link for a customer whose owner has not joined yet."""
    name, owned = await yvos_access_db.owner_state(organization_id)
    if owned:
        raise AccessChangeError("This workspace already has an owner.")
    return await _invite(
        admin,
        organization_id,
        display_workspace_name(name, organization_id),
        owner_email,
    )


async def _invite(admin, organization_id: int, name: str, email: str) -> dict:
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + INVITATION_LIFETIME
    invitation = await db_client.create_organization_invitation(
        organization_id=organization_id,
        email=email,
        role=OWNER,
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        invited_by_user_id=admin.id,
        expires_at=expires_at,
    )
    await yvos_access_db.cancel_owner_invitations(organization_id, keep=invitation.id)
    emailed = False
    if email_enabled():
        try:
            await send_invitation_email(
                to=email,
                workspace=name,
                role="Owner",
                inviter=admin.email,
                token=token,
                organization_id=organization_id,
            )
            emailed = True
        except Exception as exc:  # noqa: BLE001 - the admin still has the link
            logger.warning(
                "Owner invitation email for workspace {} failed: {}",
                organization_id,
                exc,
            )
    return {
        "organization_id": organization_id,
        "name": name,
        "owner_email": invitation.email,
        "invite_url": accept_url(token),
        "invite_expires_at": expires_at,
        "emailed": emailed,
    }
