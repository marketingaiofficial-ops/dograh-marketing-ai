"""Account emails for YourVoiceOS (fork, add-only).

The same kind of emails Vapi and Retell send: an invitation with a button,
a welcome email after sign-up, a note to the inviter when someone joins, a
note when your role changes, a password reset link and a "your password was
changed" notice, plus a new-sign-up alert to platform admins.

Every email has a plain-text and an HTML part. Sending uses the SMTP settings
of team invitations (``SMTP_HOST``/``SMTP_FROM``...). Without them nothing is
sent and every function here is a no-op that returns False.
"""

from __future__ import annotations

import asyncio
import html
import os
from dataclasses import dataclass, replace
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr

from loguru import logger

from api.constants import UI_APP_URL
from api.services.team_invite_email import _send, email_enabled

PRODUCT = "YourVoiceOS"
BRAND_COLOR = "#0f766e"

ROLE_HELP = {
    "owner": "do everything: manage billing, members and the workspace's settings",
    "admin": "do everything: manage billing, members and the workspace's settings",
    "editor": "build and test agents, see full call details and analytics, and work with campaigns. You can't manage billing or members",
    "analyst": "see everything, including transcripts and recordings, without changing anything",
    "viewer": "see agents, calls, analytics and phone numbers without changing anything or opening transcripts and recordings",
}

ROLE_LABELS = {
    "owner": "Admin",
    "admin": "Admin",
    "editor": "Developer",
    "analyst": "Analyst",
    "viewer": "Member",
}


def app_url(path: str = "") -> str:
    return f"{UI_APP_URL.rstrip('/')}{path}"


def role_label(role: str | None) -> str:
    key = (role or "").lower()
    return ROLE_LABELS.get(key) or (role or "member").replace("_", " ").capitalize()


def role_help(role: str | None) -> str:
    return ROLE_HELP.get((role or "").lower(), "")


def _is_dark(color: str) -> bool:
    """Whether white text can be read on this #RRGGBB colour."""
    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return (299 * r + 587 * g + 114 * b) / 1000 < 150


@dataclass
class Email:
    subject: str
    heading: str
    lines: list[str]
    button_text: str | None = None
    button_url: str | None = None
    footer: str = (
        "You are getting this email because of your YourVoiceOS account. "
        "If you did not expect it, you can ignore it."
    )
    product: str = PRODUCT
    color: str = BRAND_COLOR
    reply_to: str | None = None

    def branded(self, brand: dict | None) -> "Email":
        """This email in a white-label customer's name (``branding.email_brand``)."""
        name = (brand or {}).get("brand_name")
        if not name:
            return self

        def ours(text: str) -> str:
            return text.replace(PRODUCT, name)

        button_url = self.button_url
        if button_url and brand.get("dashboard_url"):
            ours_url = app_url()
            if button_url.startswith(f"{ours_url}/"):
                button_url = brand["dashboard_url"] + button_url[len(ours_url) :]

        return replace(
            self,
            button_url=button_url,
            subject=ours(self.subject),
            heading=ours(self.heading),
            lines=[ours(line) for line in self.lines],
            footer=ours(self.footer),
            product=name,
            color=brand.get("primary_color") or BRAND_COLOR,
            reply_to=brand.get("support_email"),
        )

    def text(self) -> str:
        parts = [self.heading, ""]
        parts += [line for line in self.lines]
        if self.button_url:
            parts += ["", f"{self.button_text}: {self.button_url}"]
        parts += ["", "-- ", self.product, self.footer]
        return "\n".join(parts) + "\n"

    def html(self) -> str:
        esc = html.escape
        on_button = "#ffffff" if _is_dark(self.color) else "#111111"
        accent = self.color if _is_dark(self.color) else "#334155"
        body = "".join(
            f'<p style="margin:0 0 14px;font-size:15px;line-height:1.55;color:#334155">{esc(line)}</p>'
            for line in self.lines
        )
        button = ""
        if self.button_url:
            url = esc(self.button_url, quote=True)
            button = (
                '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:22px 0 8px">'
                f'<tr><td style="border-radius:8px;background:{self.color}">'
                f'<a href="{url}" style="display:inline-block;padding:12px 22px;font-size:15px;'
                f'font-weight:600;color:{on_button};text-decoration:none;border-radius:8px">{esc(self.button_text or "Open")}</a>'
                "</td></tr></table>"
                '<p style="margin:12px 0 0;font-size:12px;line-height:1.5;color:#64748b">'
                f'Or copy this link: <a href="{url}" style="color:{accent};word-break:break-all">{url}</a></p>'
            )
        return (
            '<!DOCTYPE html><html><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{esc(self.subject)}</title></head>"
            '<body style="margin:0;padding:0;background:#f1f5f9;font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif">'
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f1f5f9;padding:28px 12px">'
            '<tr><td align="center">'
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px">'
            f'<tr><td style="padding:0 4px 14px;font-family:Menlo,Consolas,monospace;font-size:13px;letter-spacing:3px;color:{accent}">{esc(self.product.upper())}</td></tr>'
            '<tr><td style="background:#ffffff;border:1px solid #e2e8f0;border-radius:12px;padding:30px 28px">'
            f'<h1 style="margin:0 0 18px;font-size:21px;line-height:1.3;color:#0f172a">{esc(self.heading)}</h1>'
            f"{body}{button}"
            "</td></tr>"
            f'<tr><td style="padding:16px 6px 0;font-size:12px;line-height:1.5;color:#94a3b8">{esc(self.footer)}</td></tr>'
            "</table></td></tr></table></body></html>"
        )

    def message(self, to: str) -> EmailMessage:
        message = EmailMessage()
        message["Subject"] = self.subject
        sender = os.environ["SMTP_FROM"]
        message["From"] = (
            sender
            if self.product == PRODUCT
            else formataddr((self.product, parseaddr(sender)[1]))
        )
        message["To"] = to
        # Headers mail providers expect from a well-behaved sender. Missing
        # Date/Message-ID is a common spam signal.
        message["Date"] = formatdate(localtime=False, usegmt=True)
        domain = parseaddr(sender)[1].rpartition("@")[2] or None
        message["Message-ID"] = make_msgid(domain=domain)
        reply_to = self.reply_to or os.getenv("SMTP_REPLY_TO")
        if reply_to:
            message["Reply-To"] = reply_to
        message.set_content(self.text())
        message.add_alternative(self.html(), subtype="html")
        return message


async def send(to: str, email: Email) -> None:
    """Send now. Raises on any SMTP failure (callers that must not fail use
    ``notify``)."""
    await asyncio.to_thread(_send, email.message(to))


async def notify(to: str | None, email: Email) -> bool:
    """Best effort: never raises, returns whether it was sent."""
    if not to or not email_enabled():
        return False
    try:
        await send(to, email)
        return True
    except Exception as exc:  # noqa: BLE001 - any SMTP failure
        logger.warning("Email '{}' to {} failed: {}", email.subject, to, exc)
        return False


# ---------------------------------------------------------------------- #
# The emails
# ---------------------------------------------------------------------- #
def invitation(
    *, workspace: str, role: str, inviter: str | None, url: str, days: int = 7
) -> Email:
    who = inviter or "A workspace admin"
    lines = [
        f"{who} invited you to join the workspace {workspace} on {PRODUCT} as {role_label(role)}."
    ]
    if role_help(role):
        lines.append(f"As {role_label(role)} you can {role_help(role)}.")
    lines.append(
        f"The button works once and expires in {days} days. If you don't have an "
        "account yet, you'll create one with this email address."
    )
    return Email(
        subject=f"{who} invited you to {workspace} on {PRODUCT}",
        heading=f"Join {workspace}",
        lines=lines,
        button_text="Accept invitation",
        button_url=url,
        footer=(
            "You are getting this email because someone invited this address to a "
            f"{PRODUCT} workspace. If you did not expect it, ignore it and nothing happens."
        ),
    )


def welcome(
    *, name: str | None, workspace: str | None, joined_by_invite: bool
) -> Email:
    hello = f"Welcome to {PRODUCT}, {name}!" if name else f"Welcome to {PRODUCT}!"
    if joined_by_invite and workspace:
        lines = [
            f"Your account is ready and you are now a member of {workspace}.",
            "Open the dashboard to see the workspace's agents, calls and reports.",
        ]
    else:
        lines = [
            "Your account and workspace are ready.",
            "Here's how most teams start: create an agent, pick a voice and a "
            "language, then make a test call from the browser. When it sounds "
            "right, connect a phone number or a trigger.",
        ]
    lines.append("Reply to this email if you need a hand. A real person reads it.")
    return Email(
        subject=f"Welcome to {PRODUCT}",
        heading=hello,
        lines=lines,
        button_text="Open the dashboard",
        button_url=app_url("/"),
    )


def invitation_accepted(*, member: str, workspace: str, role: str) -> Email:
    return Email(
        subject=f"{member} joined {workspace}",
        heading=f"{member} joined {workspace}",
        lines=[
            f"{member} accepted your invitation and is now a {role_label(role)} in {workspace}.",
            "You can change their role or remove them on the Workspace page.",
        ],
        button_text="Open Workspace",
        button_url=app_url("/workspace"),
    )


def role_changed(*, workspace: str, old: str | None, new: str, by: str | None) -> Email:
    who = by or "A workspace admin"
    lines = [
        f"{who} changed your role in {workspace} from {role_label(old)} to {role_label(new)}."
    ]
    if role_help(new):
        lines.append(f"As {role_label(new)} you can {role_help(new)}.")
    lines.append("If this looks wrong, talk to the workspace owner.")
    return Email(
        subject=f"Your role in {workspace} is now {role_label(new)}",
        heading="Your role changed",
        lines=lines,
        button_text="Open the dashboard",
        button_url=app_url("/"),
    )


def password_reset(*, url: str, minutes: int) -> Email:
    return Email(
        subject=f"Reset your {PRODUCT} password",
        heading="Reset your password",
        lines=[
            "Someone (hopefully you) asked to reset the password for this account.",
            f"The button works once and expires in {minutes} minutes.",
            "If you did not ask for this, ignore this email. Your password stays the same.",
        ],
        button_text="Choose a new password",
        button_url=url,
    )


def password_changed() -> Email:
    return Email(
        subject=f"Your {PRODUCT} password was changed",
        heading="Your password was changed",
        lines=[
            "The password for this account was just reset, and every device was signed out.",
            "If this wasn't you, reset your password again straight away and tell your workspace owner.",
        ],
        button_text="Sign in",
        button_url=app_url("/auth/login"),
    )


def new_signup_alert(
    *, email: str, workspace: str | None, joined_by_invite: bool
) -> Email:
    how = (
        f"joined {workspace} through an invitation"
        if joined_by_invite and workspace
        else "signed up and got their own workspace"
    )
    return Email(
        subject=f"New sign-up: {email}",
        heading="New sign-up",
        lines=[f"{email} {how}."],
        button_text="Open the admin panel",
        button_url=app_url("/admin/users"),
        footer="You get this because you are a platform admin of YourVoiceOS.",
    )
