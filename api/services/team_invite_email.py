"""Email delivery for YourVoiceOS team invitations (add-only fork feature).

Optional. When ``SMTP_HOST`` and ``SMTP_FROM`` are set, invitations are
emailed, like Dograh's hosted Stack Auth does. Without them, the inviter gets
a link to send themselves. Uses only the standard library.

Settings (environment):
    SMTP_HOST, SMTP_PORT (default 587), SMTP_USERNAME, SMTP_PASSWORD,
    SMTP_FROM (e.g. "YourVoiceOS <team@example.com>"),
    SMTP_SECURITY: "starttls" (default), "ssl" or "none",
    SMTP_REPLY_TO (optional, where replies go).
The link in the email starts with ``UI_APP_URL``: set it to the dashboard's
public https address (e.g. https://app.example.com) so invitees can open it.
"""

import os
import smtplib
import ssl
from email.message import EmailMessage

from api.constants import UI_APP_URL


def email_enabled() -> bool:
    return bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM"))


def links_are_public() -> bool:
    """False while email links point at this computer (localhost), which
    nobody else can open and which spam filters distrust."""
    from urllib.parse import urlparse

    host = (urlparse(UI_APP_URL).hostname or "").lower()
    return bool(host) and host not in {"localhost", "127.0.0.1", "0.0.0.0", "::1"}


def accept_url(token: str) -> str:
    return f"{UI_APP_URL.rstrip('/')}/invite/{token}"


def _send(message: EmailMessage) -> None:
    host = os.environ["SMTP_HOST"]
    port = int(os.getenv("SMTP_PORT", "587"))
    security = os.getenv("SMTP_SECURITY", "starttls").lower()
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")
    context = ssl.create_default_context()
    if security == "ssl":
        server = smtplib.SMTP_SSL(host, port, timeout=20, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
    with server:
        if security == "starttls":
            server.starttls(context=context)
        if username:
            server.login(username, password or "")
        server.send_message(message)


async def send_invitation_email(
    *,
    to: str,
    workspace: str,
    role: str,
    inviter: str | None,
    token: str,
    organization_id: int | None = None,
) -> None:
    """Send the invitation (HTML with a button, plus plain text). Raises on
    any SMTP failure."""
    from api.services.yvos import branding, emails

    email = emails.invitation(
        workspace=workspace, role=role, inviter=inviter, url=accept_url(token)
    )
    await emails.send(to, email.branded(await branding.email_brand(organization_id)))
