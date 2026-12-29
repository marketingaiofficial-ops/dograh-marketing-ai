"""Database access for platform admins managing customers and people
(YourVoiceOS fork, add-only)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import exists, select, update

from api.db.models import (
    APIKeyModel,
    OrganizationInvitationModel,
    OrganizationModel,
    UserModel,
)
from api.db.models import organization_users_association as org_users
from api.db.yvos_access_models import YvosUserBlockModel
from api.db.yvos_models import YvosPasswordResetModel

OWNER = "owner"


class AccessChangeError(ValueError):
    """The change is not allowed; the message says why."""


def _session():
    from api.db import db_client

    return db_client.async_session()


async def _locked_user(s, user_id: int) -> UserModel:
    user = (
        await s.execute(
            select(UserModel).where(UserModel.id == user_id).with_for_update()
        )
    ).scalar_one_or_none()
    if user is None:
        raise LookupError(user_id)
    return user


class YvosAccessClient:
    # ------------------------------------------------------------------ #
    # Blocking a person
    # ------------------------------------------------------------------ #
    async def block(self, user_id: int, reason: str, blocked_by: int) -> None:
        """Take away every way in, in one transaction: the password, all open
        sessions, open password reset links and the API keys they made."""
        now = datetime.now(UTC)
        async with _session() as s:
            user = await _locked_user(s, user_id)
            if user.is_superuser:
                raise AccessChangeError(
                    "This person is a platform admin. Remove that first."
                )
            if await s.get(YvosUserBlockModel, user_id):
                raise AccessChangeError("This person is already blocked.")
            s.add(
                YvosUserBlockModel(
                    user_id=user_id,
                    blocked_at=now,
                    reason=reason,
                    blocked_by=blocked_by,
                    password_hash=user.password_hash,
                )
            )
            user.password_hash = None
            user.password_version = (user.password_version or 0) + 1
            await s.execute(
                update(APIKeyModel)
                .where(
                    APIKeyModel.created_by == user_id,
                    APIKeyModel.is_active.is_(True),
                    APIKeyModel.archived_at.is_(None),
                )
                .values(is_active=False, archived_at=now)
            )
            await s.execute(
                update(YvosPasswordResetModel)
                .where(
                    YvosPasswordResetModel.user_id == user_id,
                    YvosPasswordResetModel.used_at.is_(None),
                )
                .values(used_at=now)
            )
            await s.commit()

    async def unblock(self, user_id: int) -> None:
        """Give back the password and the API keys the block switched off.
        A key somebody deleted themselves, before or since, stays deleted."""
        async with _session() as s:
            user = await _locked_user(s, user_id)
            block = await s.get(YvosUserBlockModel, user_id)
            if block is None:
                raise AccessChangeError("This person is not blocked.")
            if user.password_hash is None:
                user.password_hash = block.password_hash
            await s.execute(
                update(APIKeyModel)
                .where(
                    APIKeyModel.created_by == user_id,
                    APIKeyModel.is_active.is_(False),
                    APIKeyModel.archived_at == block.blocked_at,
                )
                .values(is_active=True, archived_at=None)
            )
            await s.delete(block)
            await s.commit()

    async def is_blocked(self, user_id: int) -> bool:
        async with _session() as s:
            return await s.get(YvosUserBlockModel, user_id) is not None

    # ------------------------------------------------------------------ #
    # Platform admins
    # ------------------------------------------------------------------ #
    async def set_platform_admin(
        self, user_id: int, enabled: bool, *, by_user_id: int
    ) -> None:
        async with _session() as s:
            # Lock both people in a fixed order: two admins removing each
            # other at the same moment must not leave the platform without one.
            rows = (
                (
                    await s.execute(
                        select(UserModel)
                        .where(UserModel.id.in_({user_id, by_user_id}))
                        .order_by(UserModel.id)
                        .with_for_update()
                    )
                )
                .scalars()
                .all()
            )
            people = {u.id: u for u in rows}
            if user_id not in people:
                raise LookupError(user_id)
            by = people.get(by_user_id)
            if by is None or not by.is_superuser:
                raise AccessChangeError("You are not a platform admin any more.")
            if user_id == by_user_id:
                raise AccessChangeError(
                    "You can't change your own access. Ask another platform admin."
                )
            if enabled and await s.get(YvosUserBlockModel, user_id):
                raise AccessChangeError("This person is blocked. Unblock them first.")
            people[user_id].is_superuser = enabled
            await s.commit()

    # ------------------------------------------------------------------ #
    # Customers whose owner has not joined yet
    # ------------------------------------------------------------------ #
    async def create_workspace_without_owner(self, name: str) -> int:
        """Like Dograh's create_organization_with_owner, for an owner who has
        no account yet: they join through an owner invitation."""
        async with _session() as s:
            organization = OrganizationModel(
                provider_id=f"org_oss_{uuid.uuid4()}",
                name=name,
                default_member_role="viewer",
            )
            s.add(organization)
            await s.flush()
            organization_id = organization.id  # Not readable after the commit.
            await s.commit()
            return organization_id

    async def owner_state(self, organization_id: int) -> tuple[str | None, bool]:
        """(workspace name, whether it has an owner)."""
        async with _session() as s:
            row = (
                await s.execute(
                    select(
                        OrganizationModel.name,
                        exists()
                        .where(
                            org_users.c.organization_id == organization_id,
                            org_users.c.role == OWNER,
                        )
                        .label("owned"),
                    ).where(
                        OrganizationModel.id == organization_id,
                        OrganizationModel.deleted_at.is_(None),
                    )
                )
            ).one_or_none()
        if row is None:
            raise LookupError(organization_id)
        return row.name, bool(row.owned)

    async def invited_owners(
        self, organization_id: int | None = None
    ) -> dict[int, tuple[str, datetime]]:
        """Workspaces waiting for their owner: {id: (email, link expires)}."""
        i = OrganizationInvitationModel
        query = select(i.organization_id, i.email, i.expires_at).where(
            i.role == OWNER, i.accepted_at.is_(None), i.revoked_at.is_(None)
        )
        if organization_id is not None:
            query = query.where(i.organization_id == organization_id)
        async with _session() as s:
            rows = (await s.execute(query.order_by(i.id))).all()
        return {r[0]: (r[1], r[2]) for r in rows}

    async def cancel_owner_invitations(self, organization_id: int, keep: int) -> None:
        """Only the newest owner link works, also when the email changed."""
        i = OrganizationInvitationModel
        async with _session() as s:
            await s.execute(
                update(i)
                .where(
                    i.organization_id == organization_id,
                    i.role == OWNER,
                    i.id != keep,
                    i.accepted_at.is_(None),
                    i.revoked_at.is_(None),
                )
                .values(revoked_at=datetime.now(UTC))
            )
            await s.commit()


yvos_access_db = YvosAccessClient()
