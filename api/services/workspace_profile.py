"""Read/write the YourVoiceOS workspace profile (add-only fork feature)."""

import os
from datetime import UTC, datetime

from loguru import logger
from pydantic import ValidationError

from api.db import db_client
from api.enums import OrganizationConfigurationKey
from api.schemas.workspace_profile import (
    WorkspaceProfile,
    WorkspaceProfileUpdate,
    WorkspaceSetupProfileResponse,
)

_KEY = OrganizationConfigurationKey.WORKSPACE_PROFILE.value

# Only organizations created at or after this moment are ever sent to the
# setup screen, so every workspace that existed before the feature shipped
# keeps exactly the flow it had. Override with WORKSPACE_SETUP_SINCE (ISO 8601)
# or turn the screen off with WORKSPACE_SETUP_ENABLED=false.
_DEFAULT_SINCE = "2026-12-13T00:00:00+00:00"


def _setup_enabled() -> bool:
    return os.getenv("WORKSPACE_SETUP_ENABLED", "true").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _setup_since() -> datetime:
    raw = os.getenv("WORKSPACE_SETUP_SINCE", _DEFAULT_SINCE).strip()
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        logger.warning(f"Invalid WORKSPACE_SETUP_SINCE {raw!r}; using default")
        value = datetime.fromisoformat(_DEFAULT_SINCE)
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value


async def get_workspace_profile(organization_id: int) -> WorkspaceProfile | None:
    config = await db_client.get_configuration(organization_id, _KEY)
    if not config or not isinstance(config.value, dict):
        return None
    try:
        return WorkspaceProfile.model_validate(config.value)
    except ValidationError as exc:
        logger.warning(
            f"Invalid workspace profile for organization {organization_id}: {exc}"
        )
        return None


async def _needs_setup(organization_id: int, profile: WorkspaceProfile | None) -> bool:
    if profile is not None or not _setup_enabled():
        return False
    organization = await db_client.get_organization_by_id(organization_id)
    if organization is None or organization.created_at is None:
        return False
    created_at = organization.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    if created_at < _setup_since():
        return False
    counts = await db_client.get_workflow_counts(organization_id=organization_id)
    return (counts or {}).get("total", 0) == 0


async def get_workspace_profile_response(
    organization_id: int,
) -> WorkspaceSetupProfileResponse:
    profile = await get_workspace_profile(organization_id)
    return WorkspaceSetupProfileResponse(
        profile=profile, needs_setup=await _needs_setup(organization_id, profile)
    )


async def save_workspace_profile(
    organization_id: int, update: WorkspaceProfileUpdate
) -> WorkspaceSetupProfileResponse:
    existing = await get_workspace_profile(organization_id)
    profile = WorkspaceProfile(
        **update.model_dump(),
        completed_at=(existing.completed_at if existing else None) or datetime.now(UTC),
        skipped=False,
    )
    await db_client.upsert_configuration(
        organization_id, _KEY, profile.model_dump(mode="json")
    )
    return WorkspaceSetupProfileResponse(profile=profile, needs_setup=False)


async def skip_workspace_setup(organization_id: int) -> WorkspaceSetupProfileResponse:
    existing = await get_workspace_profile(organization_id)
    if existing is not None:
        # Already set up or skipped: never overwrite a real profile.
        return WorkspaceSetupProfileResponse(profile=existing, needs_setup=False)
    profile = WorkspaceProfile(skipped=True)
    await db_client.upsert_configuration(
        organization_id, _KEY, profile.model_dump(mode="json")
    )
    return WorkspaceSetupProfileResponse(profile=profile, needs_setup=False)
