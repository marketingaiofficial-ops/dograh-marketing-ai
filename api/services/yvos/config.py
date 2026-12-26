"""Settings for the YourVoiceOS add-ons, read from the environment."""

import os
from datetime import UTC, datetime


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, "true" if default else "false").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


# --- Billing -------------------------------------------------------------
# When on, every workspace created at or after BILLING_AUTO_SINCE gets a
# prepaid wallet on the default plan automatically. Older workspaces are
# billed only when an admin turns billing on for them.
def billing_auto_enabled() -> bool:
    return _bool("YVOS_BILLING_AUTO_ENABLE", False)


def billing_auto_since() -> datetime:
    raw = os.getenv("YVOS_BILLING_AUTO_SINCE", "").strip()
    if raw:
        try:
            value = datetime.fromisoformat(raw)
            return value if value.tzinfo else value.replace(tzinfo=UTC)
        except ValueError:
            pass
    return datetime(2100, 1, 1, tzinfo=UTC)


def platform_keys_org_id() -> int | None:
    """The platform admin's workspace whose provider keys new customer
    workspaces get automatically (with YVOS_BILLING_AUTO_ENABLE). Unset = off."""
    value = _int("YVOS_PLATFORM_KEYS_ORG_ID", 0)
    return value if value > 0 else None


def platform_customer_setup_uuid() -> str | None:
    """The admin's named model setup new customers get as their default
    ("Platform voice setup"). Unset = the admin's own default setup."""
    value = os.getenv("YVOS_PLATFORM_CUSTOMER_SETUP_UUID", "").strip()
    return value or None


def platform_keys_skip_providers() -> set[str]:
    """Providers whose keys are NOT given to new customers automatically.
    Default "dograh": customers run on our own model keys only (marl, Dec 26),
    not on Dograh's hosted models. Comma separated; empty = share all."""
    raw = os.getenv("YVOS_PLATFORM_KEYS_SKIP_PROVIDERS", "dograh")
    return {p.strip().lower() for p in raw.split(",") if p.strip()}


def backup_voice_enabled() -> bool:
    """Whether calls may switch to a backup voice provider. It also needs a
    model setup named "Backup voice" (see backup_voice.py)."""
    return _bool("YVOS_BACKUP_VOICE", True)


def opening_credit_paise() -> int:
    return max(0, _int("YVOS_BILLING_OPENING_CREDIT_PAISE", 0))


def min_topup_paise() -> int:
    return max(100, _int("YVOS_BILLING_MIN_TOPUP_PAISE", 50000))


def gst_rate_bps() -> int:
    """GST rate in basis points (1800 = 18%)."""
    return max(0, _int("YVOS_GST_RATE_BPS", 1800))


def seller() -> dict:
    return {
        "name": os.getenv("YVOS_SELLER_NAME", "YourVoiceOS"),
        "gstin": os.getenv("YVOS_SELLER_GSTIN", ""),
        "address": os.getenv("YVOS_SELLER_ADDRESS", ""),
        "state_code": os.getenv("YVOS_SELLER_STATE_CODE", ""),
        "email": os.getenv("YVOS_SELLER_EMAIL", ""),
        "sac": os.getenv("YVOS_SELLER_SAC", "998319"),
    }


def invoice_series() -> str:
    return os.getenv("YVOS_INVOICE_SERIES", "YV")


# --- Razorpay ------------------------------------------------------------
def razorpay_key_id() -> str:
    return os.getenv("RAZORPAY_KEY_ID", "")


def razorpay_key_secret() -> str:
    return os.getenv("RAZORPAY_KEY_SECRET", "")


def razorpay_webhook_secret() -> str:
    return os.getenv("RAZORPAY_WEBHOOK_SECRET", "")


def razorpay_configured() -> bool:
    return bool(razorpay_key_id() and razorpay_key_secret())


def gateway_fee_bps() -> int:
    """Payment gateway fee on what a customer pays, for the profit page only.
    Razorpay standard: 2% plus 18% GST on the fee = 2.36% (236)."""
    return max(0, _int("YVOS_GATEWAY_FEE_BPS", 236))


# --- Public pages (/pricing, /privacy, /terms) ---------------------------
def public_pages_enabled() -> bool:
    """Privacy and terms. Off until the owner has approved the legal details."""
    return _bool("YVOS_PUBLIC_PAGES", False)


def pricing_page_enabled() -> bool:
    """Pricing. Needs the public pages and the owner's OK on the prices."""
    return public_pages_enabled() and _bool("YVOS_PRICING_PAGE", False)


def legal_contact() -> dict:
    s = seller()
    email = os.getenv("YVOS_CONTACT_EMAIL", "") or s["email"]
    return {
        "company": s["name"],
        "address": s["address"],
        "gstin": s["gstin"],
        "email": email,
        "grievance_officer": os.getenv("YVOS_GRIEVANCE_OFFICER", ""),
        "city": os.getenv("YVOS_JURISDICTION_CITY", ""),
        "hosting": os.getenv("YVOS_HOSTING_LOCATION", "India"),
    }
