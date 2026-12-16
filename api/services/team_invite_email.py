"""Email delivery for YourVoiceOS team invitations (add-only fork feature).

Optional. When ``SMTP_HOST`` and ``SMTP_FROM`` are set, invitations are
emailed, like Dograh's hosted Stack Auth does. Without them, the inviter gets
a link to send themselves. Uses only the standard library.

Settings (environment):
    SMTP_HOST, SMTP_PORT (default 587), SMTP_USERNAME, SMTP_PASSWORD,
    SMTP_FROM (e.g. "YourVoiceOS <team@example.com>"),
    SMTP_SECURITY: "starttls" (default), "ssl" or "none".
The link in the email starts with ``UI_APP_URL``.
"""

import asyncio
import os
import smtplib
import ssl
from email.message import EmailMessage

from api.constants import UI_APP_URL


def email_enabled() -> bool:
    return bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM"))


def accept_url(token: str) -> str:
    return f"{UI_APP_URL.rstrip('/')}/invite/{token}"


def _message(
    *, to: str, workspace: str, role: str, inviter: str | None, url: str
) -> EmailMessage:
    who = inviter or "A workspace admin"
    message = EmailMessage()
    message["Subject"] = f"You're invited to join {workspace}"
    message["From"] = os.environ["SMTP_FROM"]
    message["To"] = to
    message.set_content(
        f"{who} invited you to join the workspace {workspace} as {role}.\n\n"
        f"Accept the invitation: {url}\n\n"
        "The link works once and expires in 7 days. If you did not expect "
        "this email, you can ignore it.\n"
    )
    return message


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
    *, to: str, workspace: str, role: str, inviter: str | None, token: str
) -> None:
    """Send the invitation. Raises on any SMTP failure."""
    message = _message(
        to=to, workspace=workspace, role=role, inviter=inviter, url=accept_url(token)
    )
    await asyncio.to_thread(_send, message)
