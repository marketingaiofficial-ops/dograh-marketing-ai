"""YourVoiceOS workspace setup endpoints (add-only fork feature).

New sign-ups name their workspace and say what it is for on a one-time setup
screen. The profile is stored in organization_configurations; nothing in the
call pipeline reads it.
"""

from fastapi import APIRouter, Depends

from api.db.models import UserModel
from api.schemas.workspace_profile import (
    WorkspaceProfileUpdate,
    WorkspaceSetupProfileResponse,
)
from api.services.auth.depends import get_user_with_selected_organization
from api.services.authz.context import AuthContext, get_auth_context, require
from api.services.authz.permissions import Perm
from api.services.workspace_profile import (
    get_workspace_profile_response,
    save_workspace_profile,
    skip_workspace_setup,
)

router = APIRouter(prefix="/workspace", tags=["workspace"])


@router.get(
    "/profile",
    response_model=WorkspaceSetupProfileResponse,
    dependencies=[Depends(require())],
)
async def get_profile(
    user: UserModel = Depends(get_user_with_selected_organization),
    context: AuthContext = Depends(get_auth_context),
) -> WorkspaceSetupProfileResponse:
    response = await get_workspace_profile_response(user.selected_organization_id)
    if response.needs_setup and not context.has(Perm.ORG_MANAGE):
        # Someone who joined through an invitation and may not change the
        # workspace is not sent to the one-time setup screen.
        response.needs_setup = False
    return response


@router.put(
    "/profile",
    response_model=WorkspaceSetupProfileResponse,
    dependencies=[Depends(require(Perm.ORG_MANAGE))],
)
async def put_profile(
    request: WorkspaceProfileUpdate,
    user: UserModel = Depends(get_user_with_selected_organization),
) -> WorkspaceSetupProfileResponse:
    return await save_workspace_profile(user.selected_organization_id, request)


@router.post(
    "/profile/skip",
    response_model=WorkspaceSetupProfileResponse,
    dependencies=[Depends(require())],
)
async def skip_profile(
    user: UserModel = Depends(get_user_with_selected_organization),
) -> WorkspaceSetupProfileResponse:
    return await skip_workspace_setup(user.selected_organization_id)
