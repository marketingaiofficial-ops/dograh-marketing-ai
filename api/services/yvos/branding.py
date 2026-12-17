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

import re
from typing import Any

from api.db.yvos_client import yvos_db

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_DOMAIN = re.compile(
    r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_LOGO_DATA_URL = 300_000  # ~220 KB image

FIELDS = ("brand_name", "logo_url", "primary_color", "support_email", "hide_powered_by")


class BrandingError(ValueError):
    pass


class WhiteLabelNotEnabled(BrandingError):
    """The platform admin has not turned white-label on for this workspace."""


def clean_branding(data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    name = (data.get("brand_name") or "").strip()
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
    out["hide_powered_by"] = bool(data.get("hide_powered_by"))
    return out


def clean_domain(domain: str | None) -> str | None:
    if not domain:
        return None
    value = domain.strip().lower().rstrip(".")
    value = re.sub(r"^https?://", "", value).split("/")[0]
    if not _DOMAIN.match(value):
        raise BrandingError("Domain must look like app.youragency.com.")
    return value


async def is_enabled(organization_id: int) -> bool:
    settings = await yvos_db.get_org_settings(organization_id)
    return bool(settings and settings.white_label_enabled)


async def get_branding(organization_id: int) -> dict[str, Any]:
    settings = await yvos_db.get_org_settings(organization_id)
    branding = dict(settings.branding or {}) if settings else {}
    branding["custom_domain"] = settings.custom_domain if settings else None
    branding["white_label_enabled"] = bool(settings and settings.white_label_enabled)
    return branding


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
    settings = await yvos_db.get_org_settings_by_domain(domain)
    if settings is None or not settings.white_label_enabled:
        return {}
    b = settings.branding or {}
    return {
        k: b.get(k)
        for k in ("brand_name", "logo_url", "primary_color", "hide_powered_by")
        if b.get(k) is not None
    }
