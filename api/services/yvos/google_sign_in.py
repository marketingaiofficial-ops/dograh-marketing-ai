"""Sign in and sign up with Google (fork, add-only), on our own address only.

White-label customers' addresses use email and password: see
``ON_CUSTOMER_ADDRESSES``.

Google only sends people back to addresses registered with it, so every
sign-in returns to OUR address first and is then handed to the address where
it started:

1. ``start``: the browser keeps a secret (verifier) and sends its hash. We
   remember where it started and give back the link to Google.
2. ``finish``: on our address. Google's signed answer (an ID token) is checked
   and swapped for a one-time ticket, which goes back to the starting address.
3. ``complete``: there. The ticket works once, only with the browser's own
   secret, so a stolen or planted link signs nobody in.

Only the client ID is needed: the ID token is signed by Google and bound to
one attempt by ``nonce``. No Google password, key or access token is stored.

An existing account with a password is never opened by its email alone. Emails
are not verified at sign-up here, so somebody could have made that account
with another person's address. The password is asked once, then the Google
account is linked.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlparse

from google.auth.exceptions import GoogleAuthError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from loguru import logger

from api.constants import ENABLE_SIGNUP, UI_APP_URL
from api.db import db_client
from api.db.yvos_access_client import yvos_access_db
from api.db.yvos_sign_in_client import yvos_sign_in_db
from api.services.yvos import auth_limits, brand_signup, sign_in_address
from api.utils.auth import verify_password

SETTING = "google_sign_in"
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
RETURN_PATH = "/auth/google"
_CLIENT_ID = re.compile(r"^[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com$")
_PREFIX = "yvos:google"
ATTEMPT_SECONDS = 15 * 60
TICKET_SECONDS = 5 * 60
PASSWORD_TRIES = 5
# Google's own window always names our domain, so the button is left off
# white-label addresses. The steps below also work there when this is True.
ON_CUSTOMER_ADDRESSES = False
MAX_ACCOUNT_NAME = 100


class GoogleSignInError(ValueError):
    """Shown to the person as is."""

    def __init__(self, detail: str, status: int = 400):
        super().__init__(detail)
        self.status = status


EXPIRED = "This Google sign-in has run out. Please try again."


@dataclass(frozen=True)
class SignedIn:
    user: Any


@dataclass(frozen=True)
class NewAccount:
    email: str
    name: str | None
    google_id: str
    host: str


@dataclass(frozen=True)
class PasswordNeeded:
    email: str
    ticket: str


# ---------------------------------------------------------------------- #
# Settings
# ---------------------------------------------------------------------- #
def return_address() -> str:
    """The one address to register with Google."""
    return f"{str(UI_APP_URL).rstrip('/')}{RETURN_PATH}"


async def client_id() -> str | None:
    value = await yvos_sign_in_db.get_setting(SETTING)
    saved = value.get("client_id") if isinstance(value, dict) else None
    return saved or None


async def save_client_id(value: str | None) -> None:
    cleaned = (value or "").strip()
    if cleaned and not _CLIENT_ID.match(cleaned):
        raise GoogleSignInError(
            "That is not a Google client ID. It ends with .apps.googleusercontent.com."
        )
    await yvos_sign_in_db.set_setting(
        SETTING, {"client_id": cleaned} if cleaned else None
    )


async def _starting_address(host: str | None) -> tuple[str, str]:
    """(host, address to return to). Only our own address, and customers'
    white-label addresses if allowed: a ticket is never sent anywhere else."""
    domain = (host or "").split(":")[0].strip().lower().rstrip(".")
    ours = urlparse(str(UI_APP_URL))
    if domain and domain == (ours.hostname or "").lower():
        return domain, f"{ours.scheme}://{ours.netloc}"
    owner_id = None
    if ON_CUSTOMER_ADDRESSES:
        owner_id, _ = await brand_signup.brand_owner_for_host(domain)
    if owner_id is None:
        raise GoogleSignInError("Google sign-in is not available on this address.")
    return domain, f"https://{domain}"


async def available(host: str | None) -> bool:
    if not await client_id():
        return False
    try:
        await _starting_address(host)
    except GoogleSignInError:
        return False
    return True


# ---------------------------------------------------------------------- #
# One-time records (Redis)
# ---------------------------------------------------------------------- #
def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _key(kind: str, token: str) -> str:
    return f"{_PREFIX}:{kind}:{_hash(token)}"


async def _put(kind: str, token: str, data: dict, seconds: int) -> None:
    await auth_limits._redis().set(_key(kind, token), json.dumps(data), ex=seconds)


async def _take(kind: str, token: str) -> dict:
    """Read and remove: every record works once."""
    raw = await auth_limits._redis().getdel(_key(kind, token))
    if raw is None:
        raise GoogleSignInError(EXPIRED)
    return json.loads(raw)


def _same_browser(record: dict, verifier: str) -> None:
    if not hmac.compare_digest(record["challenge"], _hash(verifier)):
        raise GoogleSignInError(EXPIRED)


# ---------------------------------------------------------------------- #
# The three steps
# ---------------------------------------------------------------------- #
async def start(host: str | None, challenge: str) -> str:
    client = await client_id()
    if not client:
        raise GoogleSignInError("Google sign-in is not set up yet.")
    domain, address = await _starting_address(host)
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    await _put(
        "attempt",
        state,
        {"host": domain, "address": address, "challenge": challenge, "nonce": nonce},
        ATTEMPT_SECONDS,
    )
    query = urlencode(
        {
            "client_id": client,
            "redirect_uri": return_address(),
            "response_type": "id_token",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "prompt": "select_account",
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def _check_with_google(token: str, client: str) -> dict:
    """Signature, issuer, audience and expiry, with Google's public keys."""
    return google_id_token.verify_oauth2_token(
        token, google_requests.Request(), client, clock_skew_in_seconds=10
    )


async def finish(state: str, token: str | None) -> str:
    """Google's answer -> the starting address with a one-time ticket."""
    attempt = await _take("attempt", state)
    back = f"{attempt['address']}{RETURN_PATH}"
    client = await client_id()
    if not token or not client:
        return f"{attempt['address']}/auth/login"
    try:
        claims = await asyncio.to_thread(_check_with_google, token, client)
    except (GoogleAuthError, ValueError) as exc:
        logger.warning("Google sign-in answer refused: {}", type(exc).__name__)
        raise GoogleSignInError("Google's answer could not be checked. Try again.")
    if not hmac.compare_digest(str(claims.get("nonce") or ""), attempt["nonce"]):
        raise GoogleSignInError(EXPIRED)
    email = str(claims.get("email") or "").strip().lower()
    if not email or str(claims.get("email_verified")).lower() != "true":
        raise GoogleSignInError("This Google account has no confirmed email address.")
    ticket = secrets.token_urlsafe(32)
    await _put(
        "ticket",
        ticket,
        {
            "google_id": str(claims["sub"]),
            "email": email,
            "name": str(claims.get("name") or "").strip()[:MAX_ACCOUNT_NAME] or None,
            "host": attempt["host"],
            "challenge": attempt["challenge"],
        },
        TICKET_SECONDS,
    )
    return f"{back}?{urlencode({'ticket': ticket})}"


async def _open(user, host: str) -> SignedIn:
    if await yvos_access_db.is_blocked(user.id):
        raise GoogleSignInError("This account can't sign in. Contact support.", 403)
    # Each white-label address is a panel of its own.
    answer = await sign_in_address.check(user, host)
    if not answer.allowed:
        raise GoogleSignInError(answer.detail, 403)
    return SignedIn(user)


async def complete(
    ticket: str, verifier: str
) -> SignedIn | NewAccount | PasswordNeeded:
    found = await _take("ticket", ticket)
    _same_browser(found, verifier)

    linked = await yvos_sign_in_db.user_of_google(found["google_id"])
    if linked is not None:
        user = await db_client.get_user_by_id(linked)
        if user is not None:
            return await _open(user, found["host"])

    user = await db_client.get_user_by_email(found["email"])
    if user is not None:
        await _open(user, found["host"])
        again = secrets.token_urlsafe(32)
        await _put(
            "link",
            again,
            {**found, "user_id": user.id, "tries": PASSWORD_TRIES},
            TICKET_SECONDS,
        )
        return PasswordNeeded(email=found["email"], ticket=again)

    _, allowed = await brand_signup.brand_owner_for_host(found["host"])
    if not ENABLE_SIGNUP or not allowed:
        raise GoogleSignInError(
            "There is no account for this email yet. Ask for an invitation.", 403
        )
    return NewAccount(
        email=found["email"],
        name=found["name"],
        google_id=found["google_id"],
        host=found["host"],
    )


async def link_with_password(ticket: str, verifier: str, password: str) -> SignedIn:
    """The first Google sign-in to an account that has a password."""
    found = await _take("link", ticket)
    _same_browser(found, verifier)
    user = await db_client.get_user_by_id(found["user_id"])
    if user is None:
        raise GoogleSignInError(EXPIRED)
    await _open(user, found["host"])
    if not user.password_hash or not verify_password(password, user.password_hash):
        if found["tries"] > 1:
            await _put(
                "link", ticket, {**found, "tries": found["tries"] - 1}, TICKET_SECONDS
            )
        raise GoogleSignInError("Wrong password.", 401)
    if not await yvos_sign_in_db.link_google(user.id, found["google_id"]):
        raise GoogleSignInError(
            "This account already uses a different Google account. "
            "Sign in with your password."
        )
    return SignedIn(user)


async def remember_new_account(user_id: int, google_id: str) -> None:
    """Never undoes a sign-up: without the link, the person can still set a
    password by email."""
    try:
        await yvos_sign_in_db.link_google(user_id, google_id)
    except Exception as exc:  # noqa: BLE001
        logger.error("Google account of user {} not saved: {}", user_id, exc)


async def allow_new_account(scope) -> None:
    """The same allowance per address as the ordinary sign-up."""
    if not auth_limits._bool("YVOS_AUTH_LIMITS", True):
        return
    address = auth_limits.client_address(scope)
    if not address:
        return
    limit = auth_limits.Limit("signup_ip", address, 20, 60 * 60)
    _, wait = await auth_limits.take([limit])
    if wait is not None:
        raise GoogleSignInError("Too many new accounts. Please try again later.", 429)
