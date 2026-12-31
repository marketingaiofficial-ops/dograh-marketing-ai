"""YourVoiceOS team invitations and role changes (add-only fork feature).

Dograh 1.55 keeps inviting members and changing roles in its separately
licensed Enterprise package. Its open-source part already has everything
underneath: the invitation table, the membership client (create, list,
revoke, accept, set role) and the role rules (``can_grant_role``). These
routes use only those, so nothing in Dograh's own code changes, and the
licence check in ``api.services.entitlements`` is left exactly as it is.

They live under ``/team`` so they never collide with the Enterprise routes
under ``/organizations``. They only work where Dograh owns membership
(local auth, which is how YourVoiceOS runs); with Stack auth they answer
409, as Dograh's own membership routes do.

Invitations are emailed when SMTP is set up (api/services/team_invite_email.py),
like Dograh's hosted version; otherwise the inviter copies the link and sends
it. The link's token is shown once; only its SHA-256 is stored.

``POST /team/workspaces`` lets a person own more workspaces (an agency keeps
one per client), using Dograh's own create_organization_with_owner.

* An invitee who already has an account signs in with that email and
  accepts.
* An invitee without one sets a password on the invitation page. This works
  even when public sign-up is off, because the invitation authorises it.
"""

import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from loguru import logger
from pydantic import BaseModel

from api.db import db_client
from api.db.membership_client import (
    InvitationUnavailableError,
    LastOwnerError,
    MembershipNotFoundError,
)
from api.db.models import UserModel
from api.routes.secret_safe import SecretSafeRoute
from api.schemas.auth import UserResponse
from api.schemas.membership import (
    AcceptInvitationRequest,
    CreatedInvitationResponse,
    CreateInvitationRequest,
    CreateWorkspaceRequest,
    InvitationLookupResponse,
    InvitationResponse,
    InvitationSignupRequest,
    InvitationSignupResponse,
    InvitationsResponse,
    MemberResponse,
    UpdateMemberRoleRequest,
    WorkspaceSummary,
)
from api.services.auth.depends import get_user
from api.services.authz.context import AuthContext, get_auth_context, require
from api.services.authz.permissions import Perm, parse_role
from api.services.membership import service
from api.services.membership.naming import (
    clean_workspace_name,
    display_workspace_name,
)
from api.services.organization_bootstrap import ensure_organization_bootstrapped
from api.services.team_invite_email import (
    email_enabled,
    links_are_public,
    send_invitation_email,
)
from api.services.yvos import branding, emails, sign_in_address
from api.utils.auth import create_jwt_token, hash_password

router = APIRouter(prefix="/team", tags=["team"], route_class=SecretSafeRoute)

INVITATION_LIFETIME = timedelta(days=7)
# Workspaces one person may create (an agency keeps one per client).
MAX_OWNED_WORKSPACES = int(os.getenv("TEAM_MAX_WORKSPACES_PER_USER", "25"))


class InvitationDeliveryResponse(BaseModel):
    """How new invitations reach people: by email, or a link to send."""

    delivery: str
    # False while links in emails point at localhost (only this computer).
    public_links: bool = True


UNAVAILABLE = "This invitation link is no longer valid. Ask for a new one."

# YourVoiceOS keeps three roles, like Retell: Admin (Dograh "admin"),
# Developer ("editor") and Member ("viewer"). Dograh's other roles stay in
# the code untouched: the owner is whoever created the workspace, and any
# existing "analyst" keeps working until someone changes it.
TEAM_ROLES = ("admin", "editor", "viewer")


def _team_role(value: str):
    role = service.parse_assignable_role(value)
    if role.value not in TEAM_ROLES:
        raise HTTPException(
            status_code=422,
            detail="Choose Admin, Developer or Member.",
        )
    return role


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _no_api_keys(request: Request) -> None:
    # Adding people or changing what they may do needs a signed-in person,
    # never a (possibly leaked) API key.
    if request.headers.get("X-API-Key"):
        raise HTTPException(status_code=403, detail="Sign in to manage members.")


async def _emails_by_id(user_ids: set[int]) -> dict[int, str | None]:
    emails: dict[int, str | None] = {}
    for user_id in user_ids:
        user = await db_client.get_user_by_id(user_id)
        emails[user_id] = user.email if user else None
    return emails


def _invitation(invitation, invited_by_email: str | None) -> InvitationResponse:
    return InvitationResponse(
        id=invitation.id,
        email=invitation.email,
        role=invitation.role,
        created_at=invitation.created_at,
        expires_at=invitation.expires_at,
        invited_by_email=invited_by_email,
    )


# ----------------------------------------------------------------------
# Managing invitations and roles (workspace admins)
# ----------------------------------------------------------------------


@router.get(
    "/invitations",
    response_model=InvitationsResponse,
    dependencies=[Depends(require(Perm.MEMBERS_MANAGE))],
)
async def list_invitations(context: AuthContext = Depends(get_auth_context)):
    service.require_dograh_managed_membership()
    pending = await db_client.list_pending_organization_invitations(
        context.organization_id
    )
    emails = await _emails_by_id(
        {i.invited_by_user_id for i in pending if i.invited_by_user_id}
    )
    return InvitationsResponse(
        invitations=[_invitation(i, emails.get(i.invited_by_user_id)) for i in pending]
    )


@router.get(
    "/invitations/delivery",
    response_model=InvitationDeliveryResponse,
    dependencies=[Depends(require(Perm.MEMBERS_MANAGE))],
)
async def invitation_delivery():
    return InvitationDeliveryResponse(
        delivery="email" if email_enabled() else "link",
        public_links=links_are_public(),
    )


@router.post(
    "/invitations",
    response_model=CreatedInvitationResponse,
    dependencies=[Depends(require(Perm.MEMBERS_MANAGE))],
)
async def create_invitation(
    body: CreateInvitationRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
):
    _no_api_keys(request)
    service.require_dograh_managed_membership()
    role = _team_role(body.role)
    service.ensure_can_grant(context, role)

    email = str(body.email).strip().lower()
    existing = await db_client.get_user_by_email(email)
    if existing and await db_client.get_membership_role(
        existing.id, context.organization_id
    ):
        raise HTTPException(
            status_code=409, detail=f"{email} is already a member of this workspace."
        )

    token = secrets.token_urlsafe(32)
    invitation = await db_client.create_organization_invitation(
        organization_id=context.organization_id,
        email=email,
        role=role.value,
        token_hash=_hash(token),
        invited_by_user_id=context.user.id,
        expires_at=datetime.now(UTC) + INVITATION_LIFETIME,
    )
    if email_enabled():
        organization = await db_client.get_organization_by_id(context.organization_id)
        try:
            await send_invitation_email(
                to=email,
                workspace=display_workspace_name(
                    organization.name if organization else None,
                    context.organization_id,
                ),
                role=role.value.capitalize(),
                inviter=context.user.email,
                token=token,
                organization_id=context.organization_id,
            )
        except Exception as exc:  # noqa: BLE001 - any SMTP failure
            logger.warning("Invitation email to {} failed: {}", email, exc)
            await db_client.revoke_organization_invitation(
                context.organization_id, invitation.id
            )
            raise HTTPException(
                status_code=502,
                detail="Could not send the invitation email. Check the email settings and try again.",
            )
        service.audit(
            "invitation_created",
            actor_user_id=context.user.id,
            organization_id=context.organization_id,
            invitation_id=invitation.id,
            role=role.value,
            delivery="email",
        )
        return CreatedInvitationResponse(
            **_invitation(invitation, context.user.email).model_dump(),
            delivery="email",
        )

    service.audit(
        "invitation_created",
        actor_user_id=context.user.id,
        organization_id=context.organization_id,
        invitation_id=invitation.id,
        role=role.value,
        delivery="link",
    )
    return CreatedInvitationResponse(
        **_invitation(invitation, context.user.email).model_dump(),
        delivery="link",
        token=token,
        accept_path=f"/invite/{token}",
    )


@router.delete(
    "/invitations/{invitation_id}",
    status_code=204,
    dependencies=[Depends(require(Perm.MEMBERS_MANAGE))],
)
async def revoke_invitation(
    invitation_id: int, context: AuthContext = Depends(get_auth_context)
):
    service.require_dograh_managed_membership()
    revoked = await db_client.revoke_organization_invitation(
        context.organization_id, invitation_id
    )
    if not revoked:
        raise HTTPException(status_code=404, detail="Invitation not found")
    service.audit(
        "invitation_revoked",
        actor_user_id=context.user.id,
        organization_id=context.organization_id,
        invitation_id=invitation_id,
    )
    return Response(status_code=204)


@router.patch(
    "/members/{user_id}",
    response_model=MemberResponse,
    dependencies=[Depends(require(Perm.MEMBERS_MANAGE))],
)
async def change_member_role(
    user_id: int,
    body: UpdateMemberRoleRequest,
    request: Request,
    context: AuthContext = Depends(get_auth_context),
):
    _no_api_keys(request)
    service.require_dograh_managed_membership()
    role = _team_role(body.role)
    # The same rule Dograh applies when removing a member: you may only act on
    # a role you could give, and only give a role you could give.
    service.ensure_can_grant(context, role)
    current = await db_client.get_membership_role(user_id, context.organization_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Member not found")
    parsed = parse_role(current)
    if parsed is not None:
        service.ensure_can_grant(context, parsed)
    try:
        previous = await db_client.set_member_role(
            context.organization_id, user_id, role.value
        )
    except MembershipNotFoundError:
        raise HTTPException(status_code=404, detail="Member not found")
    except LastOwnerError:
        raise HTTPException(status_code=409, detail=service.LAST_OWNER_MESSAGE)
    service.audit(
        "member_role_changed",
        actor_user_id=context.user.id,
        organization_id=context.organization_id,
        target_user_id=user_id,
        previous_role=previous,
        role=role.value,
    )
    members = await db_client.list_organization_members(context.organization_id)
    member = next((m for m in members if m.user_id == user_id), None)
    if member is None:
        raise HTTPException(status_code=404, detail="Member not found")
    if previous != role.value and member.email and user_id != context.user.id:
        organization = await db_client.get_organization_by_id(context.organization_id)
        await emails.notify(
            member.email,
            emails.role_changed(
                workspace=display_workspace_name(
                    organization.name if organization else None,
                    context.organization_id,
                ),
                old=previous,
                new=role.value,
                by=context.user.email,
            ).branded(await branding.email_brand(context.organization_id)),
        )
    return MemberResponse(
        user_id=member.user_id,
        email=member.email,
        role=member.role,
        joined_at=member.joined_at,
        is_you=member.user_id == context.user.id,
    )


# ----------------------------------------------------------------------
# Using an invitation (the invited person)
# ----------------------------------------------------------------------


async def _open_invitation(token: str):
    if not token or len(token) > 200:
        raise HTTPException(status_code=404, detail=UNAVAILABLE)
    invitation = await db_client.get_open_invitation_by_token_hash(_hash(token))
    if invitation is None:
        raise HTTPException(status_code=404, detail=UNAVAILABLE)
    return invitation


@router.get("/invitations/lookup", response_model=InvitationLookupResponse)
async def lookup_invitation(token: str = Query(...)):
    """What an invitation link is for. Public: the token is the credential."""
    service.require_dograh_managed_membership()
    invitation = await _open_invitation(token)
    organization = await db_client.get_organization_by_id(invitation.organization_id)
    inviter = (
        await db_client.get_user_by_id(invitation.invited_by_user_id)
        if invitation.invited_by_user_id
        else None
    )
    return InvitationLookupResponse(
        workspace_name=display_workspace_name(
            organization.name if organization else None, invitation.organization_id
        ),
        email=invitation.email,
        role=invitation.role,
        invited_by_email=inviter.email if inviter else None,
        account_exists=await db_client.get_user_by_email(invitation.email) is not None,
    )


async def _accept(token: str, user: UserModel):
    try:
        invitation = await db_client.accept_organization_invitation(
            _hash(token), user.id
        )
    except InvitationUnavailableError:
        raise HTTPException(status_code=404, detail=UNAVAILABLE)
    service.audit(
        "invitation_accepted",
        actor_user_id=user.id,
        organization_id=invitation.organization_id,
        invitation_id=invitation.id,
        role=invitation.role,
    )
    # Tell the person who sent it (best effort; never blocks joining).
    if invitation.invited_by_user_id and invitation.invited_by_user_id != user.id:
        inviter = await db_client.get_user_by_id(invitation.invited_by_user_id)
        organization = await db_client.get_organization_by_id(
            invitation.organization_id
        )
        if inviter and inviter.email:
            await emails.notify(
                inviter.email,
                emails.invitation_accepted(
                    member=user.email or invitation.email,
                    workspace=display_workspace_name(
                        organization.name if organization else None,
                        invitation.organization_id,
                    ),
                    role=invitation.role,
                ).branded(await branding.email_brand(invitation.organization_id)),
            )
    return invitation


@router.post("/invitations/accept", response_model=WorkspaceSummary)
async def accept_invitation(
    body: AcceptInvitationRequest, user: UserModel = Depends(get_user)
):
    """Join the workspace with the signed-in account the invitation was sent to."""
    service.require_dograh_managed_membership()
    invitation = await _open_invitation(body.token)
    if (user.email or "").lower() != invitation.email.lower():
        raise HTTPException(
            status_code=403,
            detail=(
                f"This invitation is for {invitation.email}. "
                "Sign in with that email to accept it."
            ),
        )
    invitation = await _accept(body.token, user)
    organization = await db_client.get_organization_by_id(invitation.organization_id)
    role = await db_client.get_membership_role(user.id, invitation.organization_id)
    return WorkspaceSummary(
        id=invitation.organization_id,
        name=display_workspace_name(
            organization.name if organization else None, invitation.organization_id
        ),
        role=role or invitation.role,
    )


@router.post("/invitations/signup", response_model=InvitationSignupResponse)
async def signup_with_invitation(body: InvitationSignupRequest):
    """Create an account for the invited email and join the workspace.

    Works while public sign-up is off: the invitation is the permission.
    The account joins only the inviting workspace; it gets no workspace of
    its own.
    """
    service.require_dograh_managed_membership()
    invitation = await _open_invitation(body.token)
    if await db_client.get_user_by_email(invitation.email):
        raise HTTPException(
            status_code=409,
            detail="An account with this email already exists. Sign in to accept.",
        )
    user = await db_client.create_user_with_email(
        email=invitation.email,
        password_hash=hash_password(body.password),
        name=body.name,
    )
    try:
        invitation = await _accept(body.token, user)
    except HTTPException:
        logger.warning("Invitation became unavailable while user {} signed up", user.id)
        raise
    return InvitationSignupResponse(
        token=create_jwt_token(user.id, user.email),
        user=UserResponse(
            id=user.id,
            email=user.email,
            name=body.name,
            organization_id=invitation.organization_id,
            provider_id=user.provider_id,
        ),
    )


# ----------------------------------------------------------------------
# More workspaces (agencies: one per client)
# ----------------------------------------------------------------------


@router.post("/workspaces", response_model=WorkspaceSummary)
async def create_workspace(
    body: CreateWorkspaceRequest,
    request: Request,
    user: UserModel = Depends(get_user),
):
    """Create another workspace owned by the caller and switch to it.

    About the user, not a workspace: it works with no workspace selected.
    Needs the Admin role (admin or owner) in at least one workspace, unless
    the caller has no workspace at all.
    """
    _no_api_keys(request)
    service.require_dograh_managed_membership()
    try:
        name = clean_workspace_name(body.name)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    memberships = await db_client.list_user_memberships(user.id)
    # Only Admins add workspaces (marl, Dec 25): someone who is only a
    # Developer or Member everywhere can't. With no workspace at all, anyone
    # can, so nobody is ever locked out.
    if memberships and not any(m.role in ("owner", "admin") for m in memberships):
        raise HTTPException(
            status_code=403,
            detail="Only Admins can add workspaces. Ask an Admin of your workspace.",
        )
    owned = [m for m in memberships if m.role == "owner"]
    if len(owned) >= MAX_OWNED_WORKSPACES:
        raise HTTPException(
            status_code=409,
            detail=f"You can own up to {MAX_OWNED_WORKSPACES} workspaces.",
        )
    organization = await db_client.create_organization_with_owner(
        name=name, owner_user_id=user.id
    )
    await sign_in_address.keep_with_panel(
        organization.id, made_from=user.selected_organization_id
    )
    await db_client.update_user_selected_organization(user.id, organization.id)
    # Same provisioning a new sign-up gets. Never raises.
    await ensure_organization_bootstrapped(organization.id, created_by=user.provider_id)
    service.audit(
        "workspace_created",
        actor_user_id=user.id,
        organization_id=organization.id,
    )
    return WorkspaceSummary(id=organization.id, name=name, role="owner")
