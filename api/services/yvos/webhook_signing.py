"""Signed outbound webhooks (fork, add-only).

When a workspace turns signing on, every webhook Dograh delivers for it
carries two extra headers so the receiver (n8n, Pabbly, GoHighLevel, any
server) can prove the request came from us and was not altered or replayed:

    X-YVOS-Timestamp: 1734350000
    X-YVOS-Signature: v1=<hex HMAC-SHA256(secret, "<timestamp>.<raw body>")>

Workspaces that never turn it on get exactly the headers they got before.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from typing import Any

import httpx
from loguru import logger

from api.db.yvos_client import yvos_db

TIMESTAMP_HEADER = "X-YVOS-Timestamp"
SIGNATURE_HEADER = "X-YVOS-Signature"
SIGNATURE_VERSION = "v1"


def generate_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def body_bytes(method: str, payload: Any) -> bytes:
    """The exact bytes httpx will send for ``json=payload``.

    Built with httpx's own request encoder, so the signature always matches
    what goes over the wire.
    """
    if method.upper() not in ("POST", "PUT", "PATCH") or payload is None:
        return b""
    return httpx.Request(method.upper(), "http://signing.invalid", json=payload).content


def compute_signature(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(
        secret.encode("utf-8"), timestamp.encode("ascii") + b"." + body, hashlib.sha256
    )
    return f"{SIGNATURE_VERSION}={mac.hexdigest()}"


def verify_signature(
    secret: str,
    timestamp: str,
    body: bytes,
    signature: str,
    tolerance_seconds: int = 300,
    now: float | None = None,
) -> bool:
    """Reference check for receivers (also used by our tests)."""
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False
    current = time.time() if now is None else now
    if abs(current - ts) > tolerance_seconds:
        return False
    expected = compute_signature(secret, timestamp, body)
    return hmac.compare_digest(expected, signature or "")


async def signature_headers(
    organization_id: int | None, method: str, payload: Any
) -> dict[str, str]:
    """Headers to add to one webhook request. Empty when signing is off.

    Never raises: a signing problem must not stop a webhook that worked before.
    """
    if not organization_id:
        return {}
    try:
        settings = await yvos_db.get_org_settings(organization_id)
        secret = settings.webhook_signing_secret if settings else None
        if not secret:
            return {}
        timestamp = str(int(time.time()))
        return {
            TIMESTAMP_HEADER: timestamp,
            SIGNATURE_HEADER: compute_signature(
                secret, timestamp, body_bytes(method, payload)
            ),
        }
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning(f"Webhook signing skipped for org {organization_id}: {exc}")
        return {}
