"""YourVoiceOS workspace profile (add-only fork feature).

Stored per organization under ``OrganizationConfigurationKey.WORKSPACE_PROFILE``.
It only describes the workspace (display name, what it is for, which languages
its agents speak). Nothing in the call pipeline reads it, so it cannot change
how agents or calls behave.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

CallDirection = Literal["inbound", "outbound", "both"]
TeamSize = Literal["just_me", "2_10", "11_50", "51_200", "200_plus"]
Persona = Literal["business", "agency", "developer", "other"]
MonthlyMinutes = Literal[
    "under_1k", "1k_5k", "5k_20k", "20k_100k", "100k_1m", "1m_plus"
]
HumanAgents = Literal["none", "under_20", "21_50", "51_200", "201_500", "500_plus"]

MAX_LIST_ITEMS = 20
MAX_ITEM_LENGTH = 60


def _clean_list(value: list[str] | None) -> list[str]:
    cleaned: list[str] = []
    for item in value or []:
        if not isinstance(item, str):
            raise ValueError("items must be strings")
        item = item.strip()
        if not item:
            continue
        if len(item) > MAX_ITEM_LENGTH:
            raise ValueError(f"items must be at most {MAX_ITEM_LENGTH} characters")
        if item not in cleaned:
            cleaned.append(item)
    if len(cleaned) > MAX_LIST_ITEMS:
        raise ValueError(f"at most {MAX_LIST_ITEMS} items")
    return cleaned


class WorkspaceProfileUpdate(BaseModel):
    """What the setup screen (or Settings) submits."""

    name: str = Field(min_length=1, max_length=60)
    persona: Persona | None = None
    monthly_minutes: MonthlyMinutes | None = None
    human_agents: HumanAgents | None = Field(
        default=None, description="Business only: size of their human calling team."
    )
    company_name: str | None = Field(default=None, max_length=120)
    website: str | None = Field(default=None, max_length=200)
    industry: str | None = Field(default=None, max_length=MAX_ITEM_LENGTH)
    use_cases: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    heard_from: list[str] = Field(
        default_factory=list, description="How did you hear about us? (chips)"
    )
    call_direction: CallDirection | None = None
    team_size: TeamSize | None = None
    timezone: str | None = Field(default=None, max_length=64)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value

    @field_validator("company_name", "website", "industry", "timezone")
    @classmethod
    def _strip_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("use_cases", "languages", "heard_from", mode="before")
    @classmethod
    def _clean(cls, value):
        return _clean_list(value)


class WorkspaceProfile(WorkspaceProfileUpdate):
    """Stored profile: the submitted fields plus when setup finished."""

    name: str = Field(default="", max_length=60)
    completed_at: datetime | None = None
    skipped: bool = False

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        return value.strip()


class WorkspaceSetupProfileResponse(BaseModel):
    profile: WorkspaceProfile | None = Field(
        default=None, description="Null until the workspace was set up or skipped."
    )
    needs_setup: bool = Field(
        description=(
            "True only for a brand-new workspace (created after this feature "
            "shipped, no agents yet, never set up or skipped). The UI shows "
            "the setup screen only then, so existing workspaces are untouched."
        )
    )
