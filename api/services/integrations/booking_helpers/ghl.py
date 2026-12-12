"""GoHighLevel booking helpers for voice agents.

Endpoints (all POST, JSON in, short JSON out, made for an LLM to read):

* ``/booking-helpers/ghl/slots``         free slots for a date (or the next days)
* ``/booking-helpers/ghl/book``          find/create the contact by phone, then book
* ``/booking-helpers/ghl/appointments``  the caller's upcoming appointments
* ``/booking-helpers/ghl/reschedule``    move an appointment
* ``/booking-helpers/ghl/cancel``        cancel an appointment

Auth: the request's ``Authorization: Bearer <GHL private integration token>``
header is forwarded to GoHighLevel and never stored or logged.
"""

from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from loguru import logger
from pydantic import BaseModel, Field

GHL_API_BASE = os.getenv("GHL_API_BASE", "https://services.leadconnectorhq.com")
# GoHighLevel versions its API with a ``Version`` header. These are the long
# standing values; newer docs also show "v3". On a version error we retry once
# with the other value, so either works.
CALENDARS_VERSION = os.getenv("GHL_CALENDARS_API_VERSION", "2021-04-15")
CONTACTS_VERSION = os.getenv("GHL_CONTACTS_API_VERSION", "2021-07-28")
FALLBACK_VERSION = os.getenv("GHL_FALLBACK_API_VERSION", "v3")
DEFAULT_TIMEZONE = os.getenv("BOOKING_HELPERS_DEFAULT_TIMEZONE", "Asia/Kolkata")
DEFAULT_COUNTRY_CODE = os.getenv("BOOKING_HELPERS_DEFAULT_COUNTRY_CODE", "+91")
REQUEST_TIMEOUT_SECS = float(os.getenv("BOOKING_HELPERS_TIMEOUT_SECS", "8"))
MAX_DAYS = 14
DAY_MS = 86_400_000

router = APIRouter(
    prefix="/booking-helpers/ghl",
    tags=["booking-helpers"],
    include_in_schema=False,
)


# ---------------------------------------------------------------- models


class SlotsRequest(BaseModel):
    calendar_id: str
    date: str | None = Field(
        default=None,
        description="YYYY-MM-DD, 'today' or 'tomorrow'. Empty = from today.",
    )
    days: int | None = Field(default=None, ge=1, le=31)
    timezone: str | None = None
    max_slots: int = Field(default=10, ge=1, le=50)


class BookRequest(BaseModel):
    calendar_id: str
    location_id: str
    start_time: str
    name: str | None = None
    phone: str | None = None
    email: str | None = None
    contact_id: str | None = None
    title: str | None = None
    notes: str | None = None
    timezone: str | None = None


class AppointmentsRequest(BaseModel):
    location_id: str
    phone: str | None = None
    email: str | None = None
    contact_id: str | None = None
    timezone: str | None = None
    include_past: bool = False


class RescheduleRequest(BaseModel):
    appointment_id: str
    start_time: str
    timezone: str | None = None


class CancelRequest(BaseModel):
    appointment_id: str


# --------------------------------------------------------------- helpers


class HelperError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _clean(value: Any) -> str:
    """Strip; treat unresolved template text and 'null'/'none' as empty."""
    if value is None:
        return ""
    text = str(value).strip()
    if not text or "{{" in text or text.lower() in {"null", "none", "undefined"}:
        return ""
    return text


def _tz(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(_clean(name) or DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


def normalize_phone(raw: str | None) -> str:
    """Best-effort E.164: '98765 43210' -> '+919876543210' (default +91)."""
    text = _clean(raw)
    if not text:
        return ""
    has_plus = text.startswith("+")
    digits = re.sub(r"\D", "", text)
    if not digits:
        return ""
    if has_plus:
        return "+" + digits
    if digits.startswith("00"):
        return "+" + digits[2:]
    cc = re.sub(r"\D", "", DEFAULT_COUNTRY_CODE)
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if cc and len(digits) == 10:
        return f"+{cc}{digits}"
    if cc and digits.startswith(cc) and len(digits) == len(cc) + 10:
        return "+" + digits
    return "+" + digits


def parse_day(value: str | None, tz: ZoneInfo) -> date:
    text = _clean(value).lower()
    today = datetime.now(tz).date()
    if not text or text == "today":
        return today
    if text == "tomorrow":
        return today + timedelta(days=1)
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise HelperError(
            400, f"date must look like 2026-12-31, got {value!r}"
        ) from exc


def parse_start(value: str, tz: ZoneInfo) -> datetime:
    """ISO date-time; a time without an offset is read in ``tz``."""
    text = _clean(value)
    if not text:
        raise HelperError(400, "start_time is required, e.g. 2026-12-31T10:30:00+05:30")
    text = text.replace(" ", "T", 1) if "T" not in text else text
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise HelperError(
            400,
            f"start_time must be ISO 8601, e.g. 2026-12-31T10:30:00+05:30, got {value!r}",
        ) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed


def spoken_label(moment: datetime, tz: ZoneInfo) -> str:
    local = moment.astimezone(tz)
    hour = local.strftime("%I").lstrip("0") or "12"
    return f"{local.strftime('%A')} {local.day} {local.strftime('%B')}, {hour}:{local.strftime('%M %p')}"


def _auth_header(request: Request) -> str:
    auth = request.headers.get("authorization", "").strip()
    if not auth:
        raise HelperError(
            401,
            "Missing GoHighLevel token. Add a Bearer token credential with your "
            "GoHighLevel private integration token to this tool.",
        )
    return auth if auth.lower().startswith("bearer ") else f"Bearer {auth}"


def _ghl_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except Exception:  # noqa: BLE001
        return response.text[:200]
    if isinstance(body, dict):
        msg = body.get("message") or body.get("error") or body.get("msg")
        if isinstance(msg, list):
            msg = "; ".join(str(m) for m in msg)
        if msg:
            return str(msg)[:200]
    return str(body)[:200]


async def ghl_request(
    method: str,
    path: str,
    *,
    auth: str,
    version: str,
    params: dict[str, Any] | None = None,
    json: dict[str, Any] | None = None,
) -> Any:
    url = f"{GHL_API_BASE.rstrip('/')}{path}"
    versions = [version] + ([FALLBACK_VERSION] if FALLBACK_VERSION != version else [])
    response: httpx.Response | None = None
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECS) as client:
        for attempt, ver in enumerate(versions):
            headers = {
                "Authorization": auth,
                "Version": ver,
                "Accept": "application/json",
            }
            try:
                response = await client.request(
                    method, url, headers=headers, params=params, json=json
                )
            except httpx.TimeoutException as exc:
                raise HelperError(504, "GoHighLevel did not answer in time") from exc
            except httpx.RequestError as exc:
                raise HelperError(502, "Could not reach GoHighLevel") from exc
            if (
                response.status_code in (400, 401, 404, 422)
                and "version" in response.text.lower()
                and attempt + 1 < len(versions)
            ):
                continue
            break
    assert response is not None
    if response.status_code >= 400:
        message = _ghl_message(response)
        logger.info(
            f"booking-helpers GHL {method} {path} -> {response.status_code}: {message}"
        )
        status = response.status_code if response.status_code < 500 else 502
        raise HelperError(status, f"GoHighLevel said: {message}")
    if not response.content:
        return {}
    try:
        return response.json()
    except Exception:  # noqa: BLE001
        return {}


async def find_contact_id(auth: str, location_id: str, phone: str, email: str) -> str:
    params: dict[str, str] = {"locationId": location_id}
    if phone:
        params["number"] = phone
    elif email:
        params["email"] = email
    else:
        return ""
    data = await ghl_request(
        "GET",
        "/contacts/search/duplicate",
        auth=auth,
        version=CONTACTS_VERSION,
        params=params,
    )
    contact = (data or {}).get("contact") if isinstance(data, dict) else None
    return _clean((contact or {}).get("id")) if isinstance(contact, dict) else ""


async def upsert_contact(
    auth: str, location_id: str, *, name: str, phone: str, email: str
) -> str:
    body: dict[str, Any] = {"locationId": location_id, "source": "Voice agent"}
    if name:
        body["name"] = name
        parts = name.split(None, 1)
        body["firstName"] = parts[0]
        if len(parts) > 1:
            body["lastName"] = parts[1]
    if phone:
        body["phone"] = phone
    if email:
        body["email"] = email
    data = await ghl_request(
        "POST", "/contacts/upsert", auth=auth, version=CONTACTS_VERSION, json=body
    )
    contact = (data or {}).get("contact") if isinstance(data, dict) else None
    contact_id = _clean((contact or {}).get("id")) if isinstance(contact, dict) else ""
    if not contact_id:
        raise HelperError(502, "GoHighLevel did not return a contact id")
    return contact_id


def _error(exc: HelperError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code, content={"ok": False, "error": exc.message}
    )


def _parse_ghl_time(value: Any, tz: ZoneInfo) -> datetime | None:
    text = _clean(value)
    if not text:
        return None
    try:
        return parse_start(text, tz)
    except HelperError:
        return None


# ---------------------------------------------------------------- routes


@router.post("/slots")
async def ghl_slots(body: SlotsRequest, request: Request):
    try:
        auth = _auth_header(request)
        tz = _tz(body.timezone)
        first_day = parse_day(body.date, tz)
        days = body.days or (1 if _clean(body.date) else 3)
        days = min(days, MAX_DAYS)
        start = datetime.combine(first_day, datetime.min.time(), tzinfo=tz)
        start_ms = int(start.timestamp() * 1000)
        params = {
            "startDate": start_ms,
            "endDate": start_ms + days * DAY_MS,
            "timezone": tz.key,
        }
        data = await ghl_request(
            "GET",
            f"/calendars/{_clean(body.calendar_id)}/free-slots",
            auth=auth,
            version=CALENDARS_VERSION,
            params=params,
        )
        slots: list[dict[str, str]] = []
        now = datetime.now(tz)
        for day_key in sorted(
            k for k in (data or {}) if re.match(r"\d{4}-\d{2}-\d{2}$", k)
        ):
            day = data.get(day_key) or {}
            raw = day.get("slots") if isinstance(day, dict) else day
            for item in raw or []:
                moment = _parse_ghl_time(item, tz)
                if moment is None or moment < now:
                    continue
                slots.append(
                    {
                        "start_time": moment.isoformat(),
                        "label": spoken_label(moment, tz),
                    }
                )
        total = len(slots)
        slots = slots[: body.max_slots]
        return {
            "ok": True,
            "timezone": tz.key,
            "from": first_day.isoformat(),
            "days": days,
            "free_slot_count": total,
            "slots": slots,
            "note": (
                "Offer two or three of these times. Use start_time exactly when booking."
                if slots
                else "No free times in this range. Offer another day."
            ),
        }
    except HelperError as exc:
        return _error(exc)


@router.post("/book")
async def ghl_book(body: BookRequest, request: Request):
    try:
        auth = _auth_header(request)
        tz = _tz(body.timezone)
        location_id = _clean(body.location_id)
        start = parse_start(body.start_time, tz)
        if start < datetime.now(tz) - timedelta(minutes=5):
            raise HelperError(400, "That time is in the past. Ask for another time.")
        phone = normalize_phone(body.phone)
        email = _clean(body.email)
        name = _clean(body.name)
        contact_id = _clean(body.contact_id)
        if not contact_id:
            if not phone and not email:
                raise HelperError(
                    400, "Need the caller's phone number or email to book."
                )
            contact_id = await upsert_contact(
                auth, location_id, name=name, phone=phone, email=email
            )
        appointment: dict[str, Any] = {
            "calendarId": _clean(body.calendar_id),
            "locationId": location_id,
            "contactId": contact_id,
            "startTime": start.isoformat(),
            "appointmentStatus": "confirmed",
            "title": _clean(body.title)
            or (f"Call booking - {name}" if name else "Call booking"),
        }
        notes = _clean(body.notes)
        if notes:
            appointment["description"] = notes[:2000]
        data = await ghl_request(
            "POST",
            "/calendars/events/appointments",
            auth=auth,
            version=CALENDARS_VERSION,
            json=appointment,
        )
        appointment_id = (
            _clean((data or {}).get("id")) if isinstance(data, dict) else ""
        )
        return {
            "ok": True,
            "booked": True,
            "appointment_id": appointment_id,
            "contact_id": contact_id,
            "start_time": start.isoformat(),
            "label": spoken_label(start, tz),
        }
    except HelperError as exc:
        return _error(exc)


@router.post("/appointments")
async def ghl_appointments(body: AppointmentsRequest, request: Request):
    try:
        auth = _auth_header(request)
        tz = _tz(body.timezone)
        contact_id = _clean(body.contact_id)
        if not contact_id:
            contact_id = await find_contact_id(
                auth,
                _clean(body.location_id),
                normalize_phone(body.phone),
                _clean(body.email),
            )
        if not contact_id:
            return {
                "ok": True,
                "appointments": [],
                "note": "No contact found for this caller.",
            }
        data = await ghl_request(
            "GET",
            f"/contacts/{contact_id}/appointments",
            auth=auth,
            version=CONTACTS_VERSION,
        )
        events = (data or {}).get("events") if isinstance(data, dict) else None
        now = datetime.now(tz)
        out = []
        for event in events or []:
            if not isinstance(event, dict):
                continue
            status = _clean(
                event.get("appointmentStatus") or event.get("status")
            ).lower()
            if status in {"cancelled", "canceled", "invalid"}:
                continue
            moment = _parse_ghl_time(event.get("startTime"), tz)
            if moment is None or (moment < now and not body.include_past):
                continue
            out.append(
                {
                    "appointment_id": _clean(event.get("id")),
                    "start_time": moment.isoformat(),
                    "label": spoken_label(moment, tz),
                    "title": _clean(event.get("title")),
                    "status": status,
                }
            )
        out.sort(key=lambda item: item["start_time"])
        return {
            "ok": True,
            "contact_id": contact_id,
            "appointments": out,
            "note": "" if out else "No upcoming appointments for this caller.",
        }
    except HelperError as exc:
        return _error(exc)


@router.post("/reschedule")
async def ghl_reschedule(body: RescheduleRequest, request: Request):
    try:
        auth = _auth_header(request)
        tz = _tz(body.timezone)
        start = parse_start(body.start_time, tz)
        if start < datetime.now(tz) - timedelta(minutes=5):
            raise HelperError(400, "That time is in the past. Ask for another time.")
        appointment_id = _clean(body.appointment_id)
        if not appointment_id:
            raise HelperError(400, "appointment_id is required")
        await ghl_request(
            "PUT",
            f"/calendars/events/appointments/{appointment_id}",
            auth=auth,
            version=CALENDARS_VERSION,
            # Sending startTime without a status resets it to the calendar
            # default, so keep it confirmed.
            json={"startTime": start.isoformat(), "appointmentStatus": "confirmed"},
        )
        return {
            "ok": True,
            "rescheduled": True,
            "appointment_id": appointment_id,
            "start_time": start.isoformat(),
            "label": spoken_label(start, tz),
        }
    except HelperError as exc:
        return _error(exc)


@router.post("/cancel")
async def ghl_cancel(body: CancelRequest, request: Request):
    try:
        auth = _auth_header(request)
        appointment_id = _clean(body.appointment_id)
        if not appointment_id:
            raise HelperError(400, "appointment_id is required")
        await ghl_request(
            "PUT",
            f"/calendars/events/appointments/{appointment_id}",
            auth=auth,
            version=CALENDARS_VERSION,
            json={"appointmentStatus": "cancelled"},
        )
        return {"ok": True, "cancelled": True, "appointment_id": appointment_id}
    except HelperError as exc:
        return _error(exc)
