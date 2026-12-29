"""Welcome emails, new-sign-up alerts and password reset (fork, add-only).

* Welcome + admin alert: a background sweep (every minute) emails people who
  signed up after this feature was installed, once each. It watches the users
  table instead of changing Dograh's sign-up code.
* Password reset: "Forgot password?" on the sign-in page emails a one-time
  link (30 minutes). Using it sets the new password through Dograh's own
  password update, which signs the account out everywhere, and sends a
  "your password was changed" notice.

Nothing is sent, and reset is unavailable, until SMTP is set up.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from loguru import logger

from api.db import db_client
from api.db.yvos_access_client import yvos_access_db
from api.db.yvos_client import yvos_db
from api.schemas.auth import MIN_PASSWORD_LENGTH
from api.services.auth.password import MAX_PASSWORD_BYTES
from api.services.team_invite_email import email_enabled
from api.services.yvos import branding, emails
from api.utils.auth import hash_password

WELCOME = "welcome"
SIGNUP_ALERT = "signup_alert"
CUTOFF_COUNTER = "welcome_email_cutoff"
# Never email someone about a sign-up older than this (e.g. after downtime).
MAX_AGE = timedelta(hours=24)

RESET_LIFETIME = timedelta(minutes=30)
RESETS_PER_HOUR = 3


class ResetError(ValueError):
    """Shown to the person as is."""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------------- #
# Welcome + admin alert
# ---------------------------------------------------------------------- #
async def _created_after() -> datetime | None:
    cutoff = await yvos_db.get_counter(CUTOFF_COUNTER)
    if cutoff is None:
        return None
    return max(datetime.fromtimestamp(cutoff, UTC), datetime.now(UTC) - MAX_AGE)


async def sweep() -> dict[str, int]:
    out = {"welcome": 0, "signup_alert": 0}
    if not email_enabled():
        return out
    since = await _created_after()
    if since is None:
        return out

    for user in await yvos_db.users_without_email(WELCOME, since):
        if not await yvos_db.claim_email(user["id"], WELCOME):
            continue
        email = emails.welcome(
            name=None,
            workspace=user["workspace"],
            joined_by_invite=bool(user["role"]) and user["role"] != "owner",
        ).branded(await branding.email_brand(user["organization_id"]))
        try:
            await emails.send(user["email"], email)
            out["welcome"] += 1
        except Exception as exc:  # noqa: BLE001 - retry on the next sweep
            logger.warning("Welcome email to user {} failed: {}", user["id"], exc)
            await yvos_db.release_email(user["id"], WELCOME)

    admins = await yvos_db.platform_admin_emails()
    for user in await yvos_db.users_without_email(SIGNUP_ALERT, since):
        if not await yvos_db.claim_email(user["id"], SIGNUP_ALERT):
            continue
        alert = emails.new_signup_alert(
            email=user["email"],
            workspace=user["workspace"],
            joined_by_invite=bool(user["role"]) and user["role"] != "owner",
        )
        for admin in admins:
            if admin.lower() != (user["email"] or "").lower():
                if await emails.notify(admin, alert):
                    out["signup_alert"] += 1
    return out


# ---------------------------------------------------------------------- #
# Password reset
# ---------------------------------------------------------------------- #
def reset_available() -> bool:
    return email_enabled()


async def request_reset(email: str) -> None:
    """Email a reset link if the address has a password account. Says
    nothing either way, so nobody can test which emails have accounts."""
    if not reset_available():
        raise ResetError("Password reset by email is not set up on this server.")
    user = await db_client.get_user_by_email(email.strip().lower())
    if user is None or not user.password_hash or not user.email:
        return
    hour_ago = datetime.now(UTC) - timedelta(hours=1)
    if await yvos_db.count_password_resets(user.id, hour_ago) >= RESETS_PER_HOUR:
        logger.info("Password reset limit reached for user {}", user.id)
        return
    token = secrets.token_urlsafe(32)
    await yvos_db.create_password_reset(
        user.id, _hash(token), datetime.now(UTC) + RESET_LIFETIME
    )
    url = emails.app_url(f"/auth/reset-password?token={token}")
    await emails.notify(
        user.email,
        emails.password_reset(
            url=url, minutes=int(RESET_LIFETIME.total_seconds() // 60)
        ).branded(await branding.email_brand(user.selected_organization_id)),
    )


async def check_reset(token: str) -> bool:
    if not token or len(token) > 200:
        return False
    return await yvos_db.open_password_reset(_hash(token)) is not None


async def confirm_reset(token: str, new_password: str) -> None:
    if len(new_password) < MIN_PASSWORD_LENGTH:
        raise ResetError(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    if len(new_password.encode()) > MAX_PASSWORD_BYTES:
        raise ResetError(f"Your password must be at most {MAX_PASSWORD_BYTES} bytes.")
    if not token or len(token) > 200:
        raise ResetError("This reset link is not valid any more. Ask for a new one.")
    user_id = await yvos_db.use_password_reset(_hash(token))
    if user_id is None:
        raise ResetError("This reset link is not valid any more. Ask for a new one.")
    user = await db_client.get_user_by_id(user_id)
    if user is None or await yvos_access_db.is_blocked(user.id):
        raise ResetError("This reset link is not valid any more. Ask for a new one.")
    password_hash = await asyncio.to_thread(hash_password, new_password)
    # Dograh's own update: bumps password_version, so every session ends.
    if (
        await db_client.change_user_password(
            user.id, user.password_version, password_hash
        )
        is None
    ):
        raise ResetError("The password changed at the same moment. Ask for a new link.")
    await emails.notify(
        user.email,
        emails.password_changed().branded(
            await branding.email_brand(user.selected_organization_id)
        ),
    )
