"""Platform admin "Log in as" a customer's user (fork, add-only).

Dograh's own superuser impersonation works only with Stack Auth. For local
(self-hosted) sign-in this mints a short-lived session token for the chosen
user, so a platform admin can see exactly what that user sees. The token is
an ordinary Dograh session token (same signing key and password version), so
it ends when it expires (2 hours) or when the user changes their password.
Every use is logged with the admin's and the user's ids.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
from loguru import logger

from api.constants import AUTH_PROVIDER, OSS_JWT_SECRET
from api.db import db_client
from api.utils.auth import decode_jwt_token

LIFETIME = timedelta(hours=2)


class LoginAsError(ValueError):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


async def login_as(admin, user_id: int) -> dict:
    if AUTH_PROVIDER != "local":
        raise LoginAsError(
            409, "Use the Superadmin page to log in as users on Stack sign-in."
        )
    if user_id == admin.id:
        raise LoginAsError(400, "That is your own account.")
    user = await db_client.get_user_by_id(user_id)
    if user is None:
        raise LoginAsError(404, "User not found.")
    if user.is_superuser:
        raise LoginAsError(403, "You can't log in as another platform admin.")
    if not user.email:
        raise LoginAsError(400, "This user has no email sign-in.")
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": str(user.id),
            "email": user.email,
            "password_version": user.password_version or 0,
            "exp": now + LIFETIME,
            "iat": now,
            "yvos_login_as_by": admin.id,
        },
        OSS_JWT_SECRET,
        algorithm="HS256",
    )
    logger.warning(
        "Platform admin {} ({}) logged in as user {} ({})",
        admin.id,
        admin.email,
        user.id,
        user.email,
    )
    return {
        "token": token,
        "expires_in": int(LIFETIME.total_seconds()),
        "user": {
            "id": user.id,
            "email": user.email,
            "organization_id": user.selected_organization_id,
        },
    }


def is_login_as(authorization: str | None) -> bool:
    """Is this request (already accepted) from such a session?"""
    try:
        claims = decode_jwt_token((authorization or "").removeprefix("Bearer ").strip())
    except jwt.PyJWTError:
        return False
    return "yvos_login_as_by" in claims
