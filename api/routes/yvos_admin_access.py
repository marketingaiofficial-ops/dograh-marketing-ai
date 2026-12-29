"""Platform admin routes for customers, people and activity (YourVoiceOS fork,
add-only). Included by ``api/routes/yvos.py`` under ``/yvos/admin``.

Changing who may get in needs a signed-in platform admin, never an API key: a
leaked key must not be able to make somebody an admin.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field, field_validator

from api.db.models import UserModel
from api.db.yvos_access_client import AccessChangeError, yvos_access_db
from api.db.yvos_audit_client import yvos_audit_db
from api.routes.secret_safe import SecretSafeRoute
from api.routes.yvos_audit import (
    SOURCES,
    AuditChange,
    AuditEntryDetail,
    AuditOption,
    _entry_fields,
)
from api.services.auth.depends import get_superuser, require_local_auth
from api.services.membership.naming import clean_workspace_name, display_workspace_name
from api.services.yvos import access
from api.services.yvos.audit_rules import ACTIONS, MODULES

router = APIRouter(route_class=SecretSafeRoute)


async def signed_in_superuser(
    user: UserModel = Depends(get_superuser),
    x_api_key: str | None = Header(None, alias="X-API-Key", include_in_schema=False),
) -> UserModel:
    if x_api_key:
        raise HTTPException(status_code=403, detail="Sign in to change access.")
    return user


class _OwnerEmail(BaseModel):
    owner_email: EmailStr

    @field_validator("owner_email")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.strip().lower()


class NewCustomerIn(_OwnerEmail):
    name: str

    @field_validator("name")
    @classmethod
    def _clean(cls, value: str) -> str:
        return clean_workspace_name(value)


class OwnerInvitationIn(_OwnerEmail):
    pass


class NewCustomerOut(BaseModel):
    organization_id: int
    name: str
    owner_email: str
    # Only when the owner has no account yet. The link is shown this once.
    invite_url: str | None = None
    invite_expires_at: datetime | None = None
    emailed: bool = False


class BlockUserIn(BaseModel):
    reason: str = Field(min_length=1, max_length=300)

    @field_validator("reason")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Give a reason")
        return value.strip()


class PlatformAdminIn(BaseModel):
    enabled: bool


class AccessChangedOut(BaseModel):
    ok: bool = True


class PlatformActivityEntry(AuditEntryDetail):
    organization_id: int
    organization_name: str


class PlatformActivityPage(BaseModel):
    entries: list[PlatformActivityEntry]
    total: int


class PlatformActivityFilters(BaseModel):
    modules: list[AuditOption]
    actions: list[AuditOption]
    sources: list[AuditOption]


# ---------------------------------------------------------------------- #
# Customers
# ---------------------------------------------------------------------- #
@router.post(
    "/customers",
    response_model=NewCustomerOut,
    dependencies=[Depends(require_local_auth)],
)
async def admin_add_customer(
    body: NewCustomerIn, admin: UserModel = Depends(signed_in_superuser)
) -> NewCustomerOut:
    """A new workspace for this owner, who is invited if they are new here."""
    try:
        return NewCustomerOut(
            **await access.add_customer(admin, body.name, body.owner_email)
        )
    except AccessChangeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post(
    "/customers/{organization_id}/owner-invitation",
    response_model=NewCustomerOut,
    dependencies=[Depends(require_local_auth)],
)
async def admin_invite_owner(
    organization_id: int,
    body: OwnerInvitationIn,
    admin: UserModel = Depends(signed_in_superuser),
) -> NewCustomerOut:
    """A fresh link for an owner who has not joined yet; older links stop."""
    try:
        return NewCustomerOut(
            **await access.invite_owner(admin, organization_id, body.owner_email)
        )
    except LookupError:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    except AccessChangeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


# ---------------------------------------------------------------------- #
# People
# ---------------------------------------------------------------------- #
async def _change(change) -> AccessChangedOut:
    try:
        await change
    except LookupError:
        raise HTTPException(status_code=404, detail="User not found.")
    except AccessChangeError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return AccessChangedOut()


@router.post(
    "/users/{user_id}/block",
    response_model=AccessChangedOut,
    dependencies=[Depends(require_local_auth)],
)
async def admin_block_user(
    user_id: int, body: BlockUserIn, admin: UserModel = Depends(signed_in_superuser)
) -> AccessChangedOut:
    """Sign this person out everywhere and stop them signing in again."""
    return await _change(yvos_access_db.block(user_id, body.reason, admin.id))


@router.post("/users/{user_id}/unblock", response_model=AccessChangedOut)
async def admin_unblock_user(
    user_id: int, _admin: UserModel = Depends(signed_in_superuser)
) -> AccessChangedOut:
    """Let this person in again, with the password they had."""
    return await _change(yvos_access_db.unblock(user_id))


@router.put("/users/{user_id}/platform-admin", response_model=AccessChangedOut)
async def admin_set_platform_admin(
    user_id: int,
    body: PlatformAdminIn,
    admin: UserModel = Depends(signed_in_superuser),
) -> AccessChangedOut:
    """Give or take away this admin panel. Nobody can change their own."""
    return await _change(
        yvos_access_db.set_platform_admin(user_id, body.enabled, by_user_id=admin.id)
    )


# ---------------------------------------------------------------------- #
# Activity on the whole platform
# ---------------------------------------------------------------------- #
def _day(value: date | None, timezone: str, *, after: bool = False) -> datetime | None:
    if value is None:
        return None
    try:
        zone = ZoneInfo(timezone)
        return datetime.combine(value + timedelta(days=int(after)), time.min, zone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(status_code=400, detail="Unknown timezone")
    except OverflowError:
        raise HTTPException(status_code=400, detail="That date is out of range.")


@router.get("/activity", response_model=PlatformActivityPage)
async def admin_activity(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=10_000_000),
    organization_id: int | None = Query(None, ge=1, le=2**31 - 1),
    module: str | None = Query(None, max_length=32),
    action: str | None = Query(None, max_length=32),
    source: Literal[tuple(SOURCES)] | None = Query(None, description="How it was done"),
    person: str | None = Query(None, max_length=200, description="Part of an email"),
    start: date | None = Query(None, description="First day, YYYY-MM-DD"),
    end: date | None = Query(None, description="Last day, YYYY-MM-DD"),
    timezone: str = Query("UTC", description="IANA time zone for the days"),
    admin: UserModel = Depends(get_superuser),
) -> PlatformActivityPage:
    """What everybody did, in every workspace, newest first."""
    if start and end and end < start:
        raise HTTPException(status_code=400, detail="End date is before start date.")
    rows, total = await yvos_audit_db.platform_page(
        limit=limit,
        offset=offset,
        organization_id=organization_id,
        source=source,
        person=person,
        module=module,
        action=action,
        start=_day(start, timezone),
        end=_day(end, timezone, after=True),
    )
    return PlatformActivityPage(
        entries=[
            PlatformActivityEntry(
                **_entry_fields(row, admin),
                ip_address=row.ip_address,
                user_agent=row.user_agent,
                changes=[AuditChange(**c) for c in row.changes or []],
                organization_id=row.organization_id,
                organization_name=display_workspace_name(name, row.organization_id),
            )
            for row, name in rows
        ],
        total=total,
    )


@router.get("/activity/filters", response_model=PlatformActivityFilters)
async def admin_activity_filters(
    _admin: UserModel = Depends(get_superuser),
) -> PlatformActivityFilters:
    def options(names: dict[str, str]) -> list[AuditOption]:
        return [AuditOption(value=k, label=v) for k, v in names.items()]

    return PlatformActivityFilters(
        modules=options(MODULES), actions=options(ACTIONS), sources=options(SOURCES)
    )
