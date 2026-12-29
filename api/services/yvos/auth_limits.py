"""Sign-in rate limits (YourVoiceOS fork, add-only).

A middleware in front of the sign-in, sign-up and password-reset endpoints, so
Dograh's own auth code stays as it is. Counters live in Redis:

* wrong passwords for one email from one address: 8 in 15 minutes
* wrong passwords from one address (any email): 40 in 15 minutes
* wrong passwords for one email from anywhere: 200 in an hour
* sign-ups per address: 20 an hour; reset emails per address: 10 an hour

An attempt is counted before it runs, so many parallel guesses cannot slip
past the limit, and is taken back unless it was a wrong password. Signing in
clears the counter for that person at that address.

If Redis is down everything is let through: a limiter outage must never lock
people out. ``YVOS_AUTH_LIMITS=false`` switches the limits off.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
from dataclasses import dataclass

import redis.asyncio as aioredis
from loguru import logger

from api.constants import REDIS_URL
from api.services.yvos.config import _bool

_MAX_BODY = 64 * 1024
_PREFIX = "yvos:auth_limit"


@dataclass(frozen=True)
class Limit:
    name: str
    subject: str
    allowed: int
    window_seconds: int

    @property
    def key(self) -> str:
        digest = hashlib.sha256(self.subject.encode()).hexdigest()[:32]
        return f"{_PREFIX}:{self.name}:{digest}"


# ---------------------------------------------------------------------- #
# Who is asking
# ---------------------------------------------------------------------- #
def _parse_ip(value: str | None):
    try:
        return ipaddress.ip_address((value or "").strip())
    except ValueError:
        return None


def client_address(scope) -> str | None:
    """The caller's public address, or None when it cannot be told.

    Forwarding headers count only when the connection itself comes from our
    own network (the Cloudflare tunnel or a reverse proxy); anyone connecting
    directly could write whatever they like in them. A private address stands
    for many people behind one proxy, so it is never limited as a whole.
    """
    peer = _parse_ip((scope.get("client") or ("",))[0])
    address = peer
    if peer is not None and not peer.is_global:
        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope.get("headers") or []
        }
        forwarded = headers.get("x-forwarded-for", "").split(",")[-1]
        address = _parse_ip(headers.get("cf-connecting-ip")) or _parse_ip(forwarded)
    if address is None or not address.is_global:
        return None
    if address.version == 6:
        # One household or phone holds a whole /64.
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


def _email(body: bytes) -> str | None:
    try:
        value = json.loads(body).get("email")
    except (ValueError, AttributeError):
        return None
    return value.strip().lower() if isinstance(value, str) and value.strip() else None


# ---------------------------------------------------------------------- #
# Counters
# ---------------------------------------------------------------------- #
_client: aioredis.Redis | None = None
_client_loop: asyncio.AbstractEventLoop | None = None


def _redis() -> aioredis.Redis:
    global _client, _client_loop
    loop = asyncio.get_running_loop()
    if _client is None or _client_loop is not loop:
        _client = aioredis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_connect_timeout=1,
            socket_timeout=1,
        )
        _client_loop = loop
    return _client


async def take(limits: list[Limit]) -> tuple[list[Limit], int | None]:
    """Count one attempt against each limit, in order.

    Returns the limits charged and, when one is used up, the seconds to wait.
    Stops at the first refusal, so attempts blocked for one address do not
    use up the allowance of the account they aim at.
    """
    charged: list[Limit] = []
    for limit in limits:
        async with _redis().pipeline(transaction=True) as pipe:
            pipe.set(limit.key, 0, ex=limit.window_seconds, nx=True)
            pipe.incr(limit.key)
            pipe.ttl(limit.key)
            _, count, ttl = await pipe.execute()
        charged.append(limit)
        if count > limit.allowed:
            return charged, max(1, int(ttl))
    return charged, None


# Never recreates an expired counter (which would have no expiry).
_GIVE_BACK = """
if tonumber(redis.call('GET', KEYS[1]) or '0') > 0 then
  return redis.call('DECR', KEYS[1])
end
return 0
"""


async def give_back(limits: list[Limit]) -> None:
    for limit in limits:
        await _redis().eval(_GIVE_BACK, 1, limit.key)


# ---------------------------------------------------------------------- #
# Middleware
# ---------------------------------------------------------------------- #
class AuthRateLimitMiddleware:
    def __init__(self, app, api_prefix: str = "/api/v1"):
        self.app = app
        self._login = f"{api_prefix}/auth/login"
        self._signups = {
            f"{api_prefix}/auth/signup",
            f"{api_prefix}/public/yvos/signup",
            f"{api_prefix}/team/invitations/signup",
        }
        self._reset = f"{api_prefix}/public/yvos/password-reset"

    def _limits(self, path: str, address: str | None, body: bytes) -> list[Limit]:
        if path == self._login:
            email = _email(body)
            limits = []
            if address:
                limits.append(Limit("login_ip", address, 40, 15 * 60))
            if email:
                limits.append(
                    Limit("login_pair", f"{email}|{address or '-'}", 8, 15 * 60)
                )
                limits.append(Limit("login_email", email, 200, 60 * 60))
            return limits
        if not address:
            return []
        if path == self._reset:
            return [Limit("reset_ip", address, 10, 60 * 60)]
        return [Limit("signup_ip", address, 20, 60 * 60)]

    async def __call__(self, scope, receive, send):
        path = (scope.get("path") or "").rstrip("/")
        if (
            scope.get("type") != "http"
            or scope.get("method") != "POST"
            or (path not in self._signups and path not in (self._login, self._reset))
            or not _bool("YVOS_AUTH_LIMITS", True)
        ):
            return await self.app(scope, receive, send)

        body, replay = await _buffer(receive)
        try:
            charged, wait = await take(self._limits(path, client_address(scope), body))
        except Exception as exc:  # noqa: BLE001 - never lock people out
            logger.warning("Sign-in limiter unavailable, letting through: {}", exc)
            return await self.app(scope, replay, send)

        if wait is not None:
            logger.warning("Too many attempts on {} (limit {})", path, charged[-1].name)
            return await _refuse(send, wait)

        status = 500

        async def watch(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, replay, watch)
        finally:
            if path == self._login and status != 401:
                try:
                    await self._settle_login(charged, signed_in=status == 200)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Sign-in limiter could not settle: {}", exc)

    @staticmethod
    async def _settle_login(charged: list[Limit], *, signed_in: bool) -> None:
        if signed_in:
            pairs = [limit.key for limit in charged if limit.name == "login_pair"]
            if pairs:
                await _redis().delete(*pairs)
            charged = [limit for limit in charged if limit.name != "login_pair"]
        await give_back(charged)


async def _buffer(receive):
    """Read the body for inspection; the app gets the same messages again."""
    messages, size = [], 0
    while True:
        message = await receive()
        messages.append(message)
        size += len(message.get("body", b""))
        if (
            message["type"] != "http.request"
            or not message.get("more_body", False)
            or size > _MAX_BODY
        ):
            break
    pending = list(messages)

    async def replay():
        return pending.pop(0) if pending else await receive()

    return b"".join(m.get("body", b"") for m in messages), replay


async def _refuse(send, wait: int) -> None:
    minutes = max(1, -(-wait // 60))
    unit = "minute" if minutes == 1 else "minutes"
    body = json.dumps(
        {"detail": f"Too many attempts. Please try again in {minutes} {unit}."}
    ).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 429,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"retry-after", str(wait).encode()),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
