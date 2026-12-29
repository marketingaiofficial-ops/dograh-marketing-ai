"""White-label branding per workspace (fork, add-only).

White-label is a paid extra that only a platform admin can turn on for a
workspace (admin panel -> customer -> White-label). Once it is on, the
workspace can set its own product name, logo, main colour, support email and
a custom dashboard domain. The dashboard applies the branding of the
signed-in workspace, and on a custom domain it shows that brand on the
sign-in page too (public lookup by host). While it is off, nothing saved is
shown anywhere and the workspace cannot change it.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import time
from typing import Any
from urllib.parse import urlparse

import httpx
from loguru import logger

from api.constants import BACKEND_API_ENDPOINT, PUBLIC_BASE_URL, UI_APP_URL
from api.db.yvos_client import yvos_db
from api.services.yvos import brand_signup

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_DOMAIN = re.compile(
    r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_LOGO_DATA_URL = 300_000  # ~220 KB image
MAX_LINK = 500
DOMAIN_CHECK_SECONDS = 300
_domain_works: dict[str, tuple[float, bool]] = {}

FIELDS = (
    "brand_name",
    "logo_url",
    "primary_color",
    "support_email",
    "privacy_url",
    "terms_url",
    "hide_powered_by",
    "allow_signup",
)
# What anyone may see on the sign-in page of a custom domain.
PUBLIC_FIELDS = (
    "brand_name",
    "logo_url",
    "primary_color",
    "privacy_url",
    "terms_url",
    "hide_powered_by",
    "allow_signup",
)


class BrandingError(ValueError):
    pass


class WhiteLabelNotEnabled(BrandingError):
    """The platform admin has not turned white-label on for this workspace."""


def _clean_link(value: str | None, label: str) -> str | None:
    link = (value or "").strip()
    if not link:
        return None
    try:
        parsed = urlparse(link)
        ok = parsed.scheme == "https" and bool(parsed.hostname)
    except ValueError:
        ok = False
    if not ok or len(link) > MAX_LINK or re.search(r"\s", link):
        raise BrandingError(f"{label} must be a full link that starts with https://.")
    return link


def clean_branding(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    # One line of plain text: it is also used in email subjects.
    name = " ".join((data.get("brand_name") or "").split())
    if name:
        if len(name) > 60:
            raise BrandingError("Brand name must be 60 characters or fewer.")
        out["brand_name"] = name
    logo = (data.get("logo_url") or "").strip()
    if logo:
        if logo.startswith("data:image/"):
            if len(logo) > MAX_LOGO_DATA_URL:
                raise BrandingError("Logo is too large. Use an image under 200 KB.")
            if logo.startswith("data:image/svg"):
                raise BrandingError("Use a PNG, JPG or WEBP logo, not SVG.")
        elif not logo.startswith("https://"):
            raise BrandingError("Logo must be an https:// link or an uploaded image.")
        out["logo_url"] = logo
    color = (data.get("primary_color") or "").strip()
    if color:
        if not _HEX.match(color):
            raise BrandingError("Colour must look like #1A73E8.")
        out["primary_color"] = color
    email = (data.get("support_email") or "").strip()
    if email:
        if not _EMAIL.match(email):
            raise BrandingError("Support email is not valid.")
        out["support_email"] = email
    for field, label in (
        ("privacy_url", "Privacy policy link"),
        ("terms_url", "Terms link"),
    ):
        link = _clean_link(data.get(field), label)
        if link:
            out[field] = link
    out["hide_powered_by"] = bool(data.get("hide_powered_by"))
    out["allow_signup"] = bool(data.get("allow_signup", True))
    return out


def clean_domain(domain: str | None) -> str | None:
    if not domain:
        return None
    value = domain.strip().lower().rstrip(".")
    value = re.sub(r"^https?://", "", value).split("/")[0]
    if not _DOMAIN.match(value):
        raise BrandingError("Domain must look like app.youragency.com.")
    return value


def our_hosts() -> set[str]:
    """The platform's own addresses. No customer's brand may ever claim them:
    it would show on everybody's sign-in page."""
    hosts = set()
    for url in (UI_APP_URL, BACKEND_API_ENDPOINT, PUBLIC_BASE_URL):
        try:
            host = urlparse(str(url or "")).hostname
        except ValueError:
            host = None
        if host:
            hosts.add(host.lower())
    return hosts


async def is_enabled(organization_id: int) -> bool:
    settings = await yvos_db.get_org_settings(organization_id)
    return bool(settings and settings.white_label_enabled)


async def get_branding(organization_id: int) -> dict[str, Any]:
    settings = await yvos_db.get_org_settings(organization_id)
    branding = dict(settings.branding or {}) if settings else {}
    branding["custom_domain"] = settings.custom_domain if settings else None
    branding["white_label_enabled"] = bool(settings and settings.white_label_enabled)
    return branding


async def _settings_in_force(organization_id: int):
    """Whose brand this workspace wears: its own, or that of the white-label
    customer on whose page it signed up. None for our own."""
    settings = await yvos_db.get_org_settings(organization_id)
    if settings is not None and settings.white_label_enabled:
        return settings
    owner_id = await brand_signup.brand_owner_of(organization_id)
    if owner_id is None:
        return None
    settings = await yvos_db.get_org_settings(owner_id)
    return settings if settings and settings.white_label_enabled else None


async def shown_branding(organization_id: int) -> dict[str, Any]:
    """For the dashboard of this workspace. ``inherited``: the brand of the
    white-label customer it signed up with, which it cannot change."""
    settings = await _settings_in_force(organization_id)
    if settings is None or settings.organization_id == organization_id:
        return await get_branding(organization_id)
    saved = settings.branding or {}
    return {
        **{k: saved[k] for k in FIELDS if saved.get(k) is not None},
        "white_label_enabled": False,
        "inherited": True,
    }


async def email_brand(organization_id: int | None) -> dict[str, Any] | None:
    """The brand for emails about this workspace, or None for our own. Never
    raises: an email in our name is better than no email."""
    if organization_id is None:
        return None
    try:
        settings = await _settings_in_force(organization_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Brand for workspace {} not loaded: {}", organization_id, exc)
        return None
    if settings is None or not (settings.branding or {}).get("brand_name"):
        return None
    brand = dict(settings.branding)
    domain = settings.custom_domain
    if domain and domain not in our_hosts() and await _opens_dashboard(domain):
        brand["dashboard_url"] = f"https://{domain}"
    return brand


async def _opens_dashboard(domain: str) -> bool:
    """Whether links may use this domain. Remembered for a few minutes; when in
    doubt no, so a link in an email always opens."""
    known = _domain_works.get(domain)
    if known and known[0] > time.monotonic():
        return known[1]
    try:
        works = await _domain_status(domain) == "connected"
    except Exception as exc:  # noqa: BLE001
        logger.warning("Domain {} could not be checked: {}", domain, exc)
        works = False
    if len(_domain_works) > 1000:
        _domain_works.clear()
    _domain_works[domain] = (time.monotonic() + DOMAIN_CHECK_SECONDS, works)
    return works


async def set_enabled(organization_id: int, enabled: bool) -> dict[str, Any]:
    """Platform admin switch. Turning it off keeps what the workspace saved
    (so turning it back on restores it) but stops it being shown."""
    await yvos_db.upsert_org_settings(organization_id, white_label_enabled=enabled)
    return await get_branding(organization_id)


async def save_branding(organization_id: int, data: dict[str, Any]) -> dict[str, Any]:
    if not await is_enabled(organization_id):
        raise WhiteLabelNotEnabled(
            "White-label is not on for this workspace. Ask the platform admin."
        )
    branding = clean_branding(data)
    domain = clean_domain(data.get("custom_domain"))
    if domain:
        if domain in our_hosts():
            raise BrandingError(
                "That is the platform's own address. Use a domain you own."
            )
        other = await yvos_db.get_org_settings_by_domain(domain)
        if other is not None and other.organization_id != organization_id:
            raise BrandingError("That domain is already used by another workspace.")
    await yvos_db.upsert_org_settings(
        organization_id, branding=branding, custom_domain=domain
    )
    return await get_branding(organization_id)


async def public_branding_for_host(host: str | None) -> dict[str, Any]:
    """Only display fields; never anything private."""
    if not host:
        return {}
    domain = host.split(":")[0].strip().lower()
    if domain in our_hosts():
        return {}
    settings = await yvos_db.get_org_settings_by_domain(domain)
    if settings is None or not settings.white_label_enabled:
        return {}
    b = settings.branding or {}
    return {k: b.get(k) for k in PUBLIC_FIELDS if b.get(k) is not None}


async def _public_addresses(domain: str) -> list[str]:
    try:
        found = await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(
                domain, 443, type=socket.SOCK_STREAM
            ),
            timeout=5,
        )
    except (OSError, UnicodeError):
        return []
    return sorted({str(item[4][0]) for item in found})


async def check_domain(organization_id: int) -> dict[str, Any]:
    """Does the saved custom domain open this dashboard yet?

    Asks the domain for our own public branding answer. Only a yes or no comes
    back, and addresses inside a private network are never contacted.
    """
    settings = await yvos_db.get_org_settings(organization_id)
    if not settings or not settings.white_label_enabled:
        raise WhiteLabelNotEnabled(
            "White-label is not on for this workspace. Ask the platform admin."
        )
    domain = settings.custom_domain
    if not domain:
        raise BrandingError("Save a custom domain first.")
    return {"domain": domain, "status": await _domain_status(domain)}


async def _domain_status(domain: str) -> str:
    addresses = await _public_addresses(domain)
    if not addresses:
        return "not_found"
    if not all(ipaddress.ip_address(a).is_global for a in addresses):
        return "not_connected"
    try:
        async with httpx.AsyncClient(timeout=6, follow_redirects=False) as client:
            res = await client.get(f"https://{domain}/api/v1/public/yvos/branding")
        body = res.json() if res.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        body = None
    ours = isinstance(body, dict) and "white_label_enabled" in body
    return "connected" if ours else "not_connected"
