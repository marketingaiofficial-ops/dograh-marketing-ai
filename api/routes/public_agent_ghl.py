"""GoHighLevel-friendly public trigger endpoints.

GoHighLevel's standard (free) workflow "Webhook" action can only POST its
fixed contact payload to a URL. It cannot set request headers or shape the
JSON body, so it cannot call ``/public/agent/{uuid}`` directly (that endpoint
needs an ``X-API-Key`` header and a top-level ``phone_number``).

These endpoints accept GoHighLevel's payload as-is and translate it into the
normal API-trigger request:

* API key: ``X-API-Key`` header if present, otherwise ``customData.api_key``
  (add it as a Custom Data item on the GoHighLevel Webhook action).
* Phone: ``customData.phone_number``, else the contact's ``phone``.
* Context: contact name/email/id plus any other Custom Data items become the
  run's ``initial_context`` (the API key is never copied into it).

Everything after that (org-scoped trigger lookup, telephony checks, quota,
concurrency, call start) is the unchanged ``public_agent`` flow.
"""

import json
import re
from typing import Any

from fastapi import APIRouter, Body, Header, HTTPException
from loguru import logger

from api.routes.model_connections import SecretSafeRoute
from api.routes.public_agent import (
    TriggerCallRequest,
    TriggerCallResponse,
    _initiate_call,
    _resolve_trigger_target,
)

router = APIRouter(prefix="/public/agent/ghl", route_class=SecretSafeRoute)

# Contact fields from GoHighLevel's standard webhook payload that are copied
# into initial_context (as GHL sends them, plus contact_id renamed).
_CONTACT_FIELDS = ("first_name", "last_name", "full_name", "email", "company_name")
_API_KEY_FIELDS = ("api_key", "x_api_key", "X-API-Key")
_MAX_CUSTOM_FIELDS = 50
_MAX_VALUE_CHARS = 2_000


def _custom_data(payload: dict[str, Any]) -> dict[str, Any]:
    custom = payload.get("customData")
    return custom if isinstance(custom, dict) else {}


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def build_trigger_request_from_ghl(
    payload: dict[str, Any],
) -> tuple[TriggerCallRequest, str | None]:
    """Translate a GoHighLevel webhook payload into a trigger request.

    Returns the request and the API key found in Custom Data (if any).
    Raises HTTPException(422) when no phone number can be found.
    """
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="Body must be a JSON object")

    custom = _custom_data(payload)

    api_key = None
    for field in _API_KEY_FIELDS:
        api_key = _clean_str(custom.get(field))
        if api_key:
            break

    phone = _clean_str(custom.get("phone_number")) or _clean_str(payload.get("phone"))
    if not phone:
        raise HTTPException(
            status_code=422,
            detail="No phone number: the contact has no phone and customData.phone_number is empty",
        )

    context: dict[str, Any] = {}
    for field in _CONTACT_FIELDS:
        value = _clean_str(payload.get(field))
        if value:
            context[field] = value[:_MAX_VALUE_CHARS]
    contact_id = _clean_str(payload.get("contact_id"))
    if contact_id:
        context["ghl_contact_id"] = contact_id[:_MAX_VALUE_CHARS]
    location = payload.get("location")
    if isinstance(location, dict) and _clean_str(location.get("id")):
        context["ghl_location_id"] = _clean_str(location.get("id"))

    extra_count = 0
    for key, value in custom.items():
        if key in _API_KEY_FIELDS or key == "phone_number":
            continue
        if extra_count >= _MAX_CUSTOM_FIELDS:
            break
        if isinstance(value, (str, int, float, bool)) or value is None:
            context[str(key)[:100]] = (
                value[:_MAX_VALUE_CHARS] if isinstance(value, str) else value
            )
            extra_count += 1

    return TriggerCallRequest(phone_number=phone, initial_context=context), api_key


async def _handle(
    uuid: str,
    payload: dict[str, Any],
    x_api_key: str | None,
    *,
    use_draft: bool,
) -> TriggerCallResponse:
    request, body_api_key = build_trigger_request_from_ghl(payload)
    api_key = _clean_str(x_api_key) or body_api_key
    if not api_key:
        raise HTTPException(
            status_code=401,
            detail="Missing API key: add Custom Data item api_key on the Webhook action",
        )
    return await _initiate_call(
        uuid,
        request,
        api_key,
        use_draft=use_draft,
        target_resolver=_resolve_trigger_target,
    )


@router.post("/{uuid}", response_model=TriggerCallResponse)
async def initiate_call_from_ghl(
    uuid: str,
    payload: dict[str, Any] = Body(...),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
):
    """Start a call on the published agent from a GoHighLevel Webhook action."""
    return await _handle(uuid, payload, x_api_key, use_draft=False)


@router.post("/test/{uuid}", response_model=TriggerCallResponse)
async def initiate_call_from_ghl_test(
    uuid: str,
    payload: dict[str, Any] = Body(...),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
):
    """Start a call on the latest draft from a GoHighLevel Webhook action."""
    return await _handle(uuid, payload, x_api_key, use_draft=True)


# ---------------------------------------------------------------------------
# One link for every platform
# ---------------------------------------------------------------------------
# The API Trigger panel shows ``/public/agent/{uuid}`` (and ``/test/{uuid}``).
# n8n, Pabbly and GoHighLevel's paid Custom Webhook send the normal trigger
# body there (top-level ``phone_number``), which keeps working exactly as
# before. GoHighLevel's free Webhook action can only send its fixed contact
# payload, which that endpoint would reject with 422. This middleware spots
# that payload (no top-level ``phone_number``, but GoHighLevel's
# ``contact_id`` / ``customData``) and routes it to the ``/ghl/`` handler
# above, so the panel's link also works from the free Webhook. Requests that
# carry ``phone_number`` are never touched.

_MAX_SNIFF_BYTES = 1_000_000
_GHL_MARKER_FIELDS = ("contact_id", "customData")
_RESERVED_SEGMENTS = {"ghl", "test", "workflow"}


def looks_like_ghl_webhook_payload(payload: Any) -> bool:
    """True for GoHighLevel's standard webhook body that lacks phone_number."""
    return (
        isinstance(payload, dict)
        and "phone_number" not in payload
        and any(field in payload for field in _GHL_MARKER_FIELDS)
    )


class GHLWebhookCompatMiddleware:
    """Route GoHighLevel free-Webhook bodies sent to the panel's normal link."""

    def __init__(self, app, api_prefix: str = "/api/v1"):
        self.app = app
        self._path_re = re.compile(
            rf"^{re.escape(api_prefix)}/public/agent/(?:(test)/)?([^/]+)/?$"
        )
        self._api_prefix = api_prefix

    def _ghl_path(self, path: str) -> str | None:
        match = self._path_re.match(path)
        if not match or match.group(2) in _RESERVED_SEGMENTS:
            return None
        test = "test/" if match.group(1) else ""
        return f"{self._api_prefix}/public/agent/ghl/{test}{match.group(2)}"

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") != "POST":
            return await self.app(scope, receive, send)
        ghl_path = self._ghl_path(scope.get("path", ""))
        if ghl_path is None:
            return await self.app(scope, receive, send)

        # Buffer the body so it can be inspected and then replayed unchanged.
        chunks: list[bytes] = []
        size = 0
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] != "http.request":
                # Client went away; let the app see the same message.
                return await self.app(scope, _replay_once(message, receive), send)
            chunk = message.get("body", b"")
            chunks.append(chunk)
            size += len(chunk)
            more_body = message.get("more_body", False)
            if size > _MAX_SNIFF_BYTES:
                break
        body = b"".join(chunks)

        if not more_body and size <= _MAX_SNIFF_BYTES:
            try:
                payload = json.loads(body) if body else None
            except ValueError:
                payload = None
            if looks_like_ghl_webhook_payload(payload):
                logger.info(
                    "GoHighLevel webhook body on the normal trigger link; "
                    "handling it as the /ghl/ trigger"
                )
                scope = dict(scope)
                scope["path"] = ghl_path
                scope["raw_path"] = ghl_path.encode()

        first = {"type": "http.request", "body": body, "more_body": more_body}
        return await self.app(scope, _replay_once(first, receive), send)


def _replay_once(first_message: dict, receive):
    """ASGI receive that returns ``first_message`` once, then delegates."""
    pending = [first_message]

    async def replay_receive():
        if pending:
            return pending.pop()
        return await receive()

    return replay_receive
