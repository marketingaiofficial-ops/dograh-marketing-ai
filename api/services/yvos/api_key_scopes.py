"""API keys limited to chosen actions (fork, add-only).

A Dograh API key acts as the person who created it, with their whole role.
Here a workspace admin can limit a key to a set of permissions, for example
"start calls only" for an n8n flow. The limit can only narrow what the
creator's role allows; a key without a limit behaves exactly as before.

Enforcement needs a few lines in Dograh's auth code (only with marl's OK):
API-key login records the key id on the user object (API_KEY_ID_ATTR), and
``resolve_auth_context`` / ``ensure_api_key_permission`` call
``restrict_permissions`` / ``key_allows`` below.
"""

from __future__ import annotations

from typing import Iterable

from api.db.yvos_client import yvos_db
from api.services.authz.permissions import Perm

API_KEY_ID_ATTR = "_yvos_api_key_id"

# Workspace-administration permissions are left out on purpose: a script
# never needs members.manage, org.ownership and the like.
SCOPABLE_PERMISSIONS: tuple[Perm, ...] = (
    Perm.WORKFLOWS_READ,
    Perm.WORKFLOWS_WRITE,
    Perm.WORKFLOWS_PUBLISH,
    Perm.CALLS_READ,
    Perm.CALLS_CONTENT_READ,
    Perm.CALLS_CREATE,
    Perm.CAMPAIGNS_READ,
    Perm.CAMPAIGNS_WRITE,
    Perm.CAMPAIGNS_RUN,
    Perm.SETTINGS_READ,
)

PRESETS: dict[str, tuple[Perm, ...]] = {
    "start_calls": (Perm.CALLS_CREATE, Perm.WORKFLOWS_READ),
    "read_only": (
        Perm.WORKFLOWS_READ,
        Perm.CALLS_READ,
        Perm.CALLS_CONTENT_READ,
        Perm.CAMPAIGNS_READ,
    ),
    "campaigns": (
        Perm.CAMPAIGNS_READ,
        Perm.CAMPAIGNS_WRITE,
        Perm.CAMPAIGNS_RUN,
        Perm.WORKFLOWS_READ,
        Perm.CALLS_READ,
    ),
}


def normalize(permissions: Iterable[str]) -> list[str]:
    """Validate and de-duplicate requested permissions, in a stable order."""
    allowed = {p.value for p in SCOPABLE_PERMISSIONS}
    requested = set()
    for value in permissions:
        if value not in allowed:
            raise ValueError(f"'{value}' cannot be given to an API key")
        requested.add(value)
    return [p.value for p in SCOPABLE_PERMISSIONS if p.value in requested]


def _key_id(value) -> int | None:
    """Only a real integer id counts; anything else means "no key"."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


async def restrict_permissions(user, permissions: frozenset[Perm]) -> frozenset[Perm]:
    """Narrow a role's permissions to the key's limit, if it has one."""
    api_key_id = _key_id(getattr(user, API_KEY_ID_ATTR, None))
    if api_key_id is None:
        return permissions
    scope = await yvos_db.get_api_key_scope(api_key_id)
    if scope is None:
        return permissions
    allowed = set()
    for value in scope:
        try:
            allowed.add(Perm(value))
        except ValueError:
            continue
    return frozenset(p for p in permissions if p in allowed)


async def key_allows(api_key_id: int | None, permission: Perm) -> bool:
    api_key_id = _key_id(api_key_id)
    if api_key_id is None:
        return True
    scope = await yvos_db.get_api_key_scope(api_key_id)
    return scope is None or permission.value in scope


def enforced() -> bool:
    """True once Dograh's auth code calls this module (the approved hook)."""
    from api.services.authz import context

    return hasattr(context, "yvos_restrict_permissions")
