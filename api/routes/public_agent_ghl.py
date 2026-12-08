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

from typing import Any

from fastapi import APIRouter, Body, Header, HTTPException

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
