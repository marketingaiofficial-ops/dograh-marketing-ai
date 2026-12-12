"""GoHighLevel booking helper endpoints, against a fake GoHighLevel API."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.services.integrations.booking_helpers import ghl
from api.services.integrations.booking_helpers.ghl import normalize_phone, parse_start

IST = ZoneInfo("Asia/Kolkata")


class FakeGHL:
    def __init__(self, *, reject_version: str | None = None):
        self.calls: list[httpx.Request] = []
        self.reject_version = reject_version
        tomorrow = (datetime.now(IST) + timedelta(days=1)).date()
        self.day = tomorrow.isoformat()

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if (
            self.reject_version
            and request.headers.get("Version") == self.reject_version
        ):
            return httpx.Response(400, json={"message": "Version header is invalid"})
        path = request.url.path
        if path.endswith("/free-slots"):
            past = (datetime.now(IST) - timedelta(hours=2)).isoformat()
            return httpx.Response(
                200,
                json={
                    self.day: {
                        "slots": [
                            f"{self.day}T10:00:00+05:30",
                            f"{self.day}T10:30:00+05:30",
                            f"{self.day}T11:00:00+05:30",
                        ]
                    },
                    datetime.now(IST).date().isoformat(): {"slots": [past]},
                    "traceId": "x",
                },
            )
        if path == "/contacts/upsert":
            return httpx.Response(201, json={"new": True, "contact": {"id": "c123"}})
        if path == "/contacts/search/duplicate":
            return httpx.Response(200, json={"contact": {"id": "c123"}})
        if path == "/contacts/c123/appointments":
            future = (datetime.now(IST) + timedelta(days=2)).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            return httpx.Response(
                200,
                json={
                    "events": [
                        {
                            "id": "a1",
                            "startTime": future,
                            "appointmentStatus": "confirmed",
                            "title": "Demo",
                        },
                        {
                            "id": "a2",
                            "startTime": future,
                            "appointmentStatus": "cancelled",
                        },
                        {
                            "id": "a3",
                            "startTime": "2020-01-01 10:00:00",
                            "appointmentStatus": "confirmed",
                        },
                    ]
                },
            )
        if path == "/calendars/events/appointments":
            return httpx.Response(
                201, json={"id": "appt1", **json.loads(request.content)}
            )
        if path.startswith("/calendars/events/appointments/"):
            return httpx.Response(200, json={"id": path.rsplit("/", 1)[-1]})
        return httpx.Response(404, json={"message": "not found"})


@pytest.fixture
def fake(monkeypatch):
    fake_api = FakeGHL()
    real_client = httpx.AsyncClient

    def client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(fake_api.handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(ghl.httpx, "AsyncClient", client_factory)
    return fake_api


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(ghl.router, prefix="/api/v1")
    return TestClient(app)


AUTH = {"Authorization": "Bearer pit-test"}


def test_routes_are_registered_on_the_main_app():
    from api.app import app

    paths = {getattr(r, "path", "") for r in app.routes}
    for name in ("slots", "book", "appointments", "reschedule", "cancel"):
        assert f"/api/v1/booking-helpers/ghl/{name}" in paths
    # Kept out of the public API schema / SDKs.
    assert "booking-helpers" not in json.dumps(app.openapi())


def test_slots_converts_date_to_epoch_ms_and_returns_spoken_labels(fake, client):
    r = client.post(
        "/api/v1/booking-helpers/ghl/slots",
        json={"calendar_id": "cal1", "date": fake.day, "max_slots": 2},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    req = fake.calls[0]
    start = datetime.fromisoformat(fake.day).replace(tzinfo=IST)
    assert req.url.params["startDate"] == str(int(start.timestamp() * 1000))
    assert (
        int(req.url.params["endDate"]) - int(req.url.params["startDate"]) == 86_400_000
    )
    assert req.url.params["timezone"] == "Asia/Kolkata"
    assert req.headers["Authorization"] == "Bearer pit-test"
    assert req.headers["Version"] == "2021-04-15"
    assert body["free_slot_count"] == 3  # past slot dropped
    assert len(body["slots"]) == 2
    assert body["slots"][0]["start_time"].startswith(f"{fake.day}T10:00:00")
    assert "10:00 AM" in body["slots"][0]["label"]


def test_slots_without_date_looks_three_days_ahead(fake, client):
    r = client.post(
        "/api/v1/booking-helpers/ghl/slots", json={"calendar_id": "cal1"}, headers=AUTH
    )
    assert r.status_code == 200
    req = fake.calls[0]
    assert (
        int(req.url.params["endDate"]) - int(req.url.params["startDate"])
        == 3 * 86_400_000
    )


def test_missing_token_gives_clear_error(fake, client):
    r = client.post("/api/v1/booking-helpers/ghl/slots", json={"calendar_id": "cal1"})
    assert r.status_code == 401
    assert "token" in r.json()["error"].lower()
    assert fake.calls == []


def test_book_upserts_contact_by_phone_then_books(fake, client):
    start = f"{fake.day}T10:30:00+05:30"
    r = client.post(
        "/api/v1/booking-helpers/ghl/book",
        json={
            "calendar_id": "cal1",
            "location_id": "loc1",
            "start_time": start,
            "name": "Ravi Kumar",
            "phone": "98765 43210",
            "contact_id": "{{initial_context.ghl_contact_id}}",  # unresolved -> ignored
        },
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["booked"] is True and body["appointment_id"] == "appt1"
    upsert = json.loads(fake.calls[0].content)
    assert upsert["phone"] == "+919876543210"
    assert upsert["firstName"] == "Ravi" and upsert["lastName"] == "Kumar"
    assert fake.calls[0].headers["Version"] == "2021-07-28"
    appt = json.loads(fake.calls[1].content)
    assert appt["contactId"] == "c123" and appt["calendarId"] == "cal1"
    assert appt["startTime"] == datetime.fromisoformat(start).isoformat()
    assert appt["appointmentStatus"] == "confirmed"


def test_book_uses_known_contact_id_without_upsert(fake, client):
    r = client.post(
        "/api/v1/booking-helpers/ghl/book",
        json={
            "calendar_id": "cal1",
            "location_id": "loc1",
            "start_time": f"{fake.day} 11:00",
            "contact_id": "known1",
        },
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    assert len(fake.calls) == 1
    appt = json.loads(fake.calls[0].content)
    assert appt["contactId"] == "known1"
    assert appt["startTime"].endswith("+05:30")  # naive time read in IST


def test_book_rejects_past_time_and_missing_contact_details(fake, client):
    r = client.post(
        "/api/v1/booking-helpers/ghl/book",
        json={
            "calendar_id": "c",
            "location_id": "l",
            "start_time": "2020-01-01T10:00:00+05:30",
            "phone": "9876543210",
        },
        headers=AUTH,
    )
    assert r.status_code == 400 and "past" in r.json()["error"]
    r = client.post(
        "/api/v1/booking-helpers/ghl/book",
        json={
            "calendar_id": "c",
            "location_id": "l",
            "start_time": f"{fake.day}T10:00:00+05:30",
        },
        headers=AUTH,
    )
    assert r.status_code == 400 and "phone" in r.json()["error"]
    assert fake.calls == []


def test_appointments_lists_only_upcoming_active(fake, client):
    r = client.post(
        "/api/v1/booking-helpers/ghl/appointments",
        json={"location_id": "loc1", "phone": "+91 98765 43210"},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert [a["appointment_id"] for a in body["appointments"]] == ["a1"]
    assert fake.calls[0].url.params["number"] == "+919876543210"


def test_reschedule_and_cancel(fake, client):
    new_time = f"{fake.day}T11:00:00+05:30"
    r = client.post(
        "/api/v1/booking-helpers/ghl/reschedule",
        json={"appointment_id": "a1", "start_time": new_time},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    sent = json.loads(fake.calls[0].content)
    assert fake.calls[0].method == "PUT"
    assert sent == {
        "startTime": datetime.fromisoformat(new_time).isoformat(),
        "appointmentStatus": "confirmed",
    }
    r = client.post(
        "/api/v1/booking-helpers/ghl/cancel",
        json={"appointment_id": "a1"},
        headers=AUTH,
    )
    assert r.status_code == 200
    assert json.loads(fake.calls[1].content) == {"appointmentStatus": "cancelled"}


def test_version_error_retries_once_with_v3(monkeypatch, client):
    fake_api = FakeGHL(reject_version="2021-04-15")
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        ghl.httpx,
        "AsyncClient",
        lambda *a, **k: real_client(
            *a, **{**k, "transport": httpx.MockTransport(fake_api.handler)}
        ),
    )
    r = client.post(
        "/api/v1/booking-helpers/ghl/cancel",
        json={"appointment_id": "a1"},
        headers=AUTH,
    )
    assert r.status_code == 200, r.text
    assert [c.headers["Version"] for c in fake_api.calls] == ["2021-04-15", "v3"]


def test_ghl_errors_are_passed_back_readably(monkeypatch, client):
    real_client = httpx.AsyncClient
    handler = lambda req: httpx.Response(
        422, json={"message": ["The slot you have selected is no longer available"]}
    )
    monkeypatch.setattr(
        ghl.httpx,
        "AsyncClient",
        lambda *a, **k: real_client(
            *a, **{**k, "transport": httpx.MockTransport(handler)}
        ),
    )
    r = client.post(
        "/api/v1/booking-helpers/ghl/book",
        json={
            "calendar_id": "c",
            "location_id": "l",
            "start_time": "2099-01-01T10:00:00+05:30",
            "contact_id": "x",
        },
        headers=AUTH,
    )
    assert r.status_code == 422
    assert "no longer available" in r.json()["error"]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("9876543210", "+919876543210"),
        ("09876543210", "+919876543210"),
        ("919876543210", "+919876543210"),
        ("+1 (415) 555-0123", "+14155550123"),
        ("0044 20 7946 0958", "+442079460958"),
        ("{{initial_context.caller_number}}", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


def test_parse_start_variants():
    assert parse_start("2026-12-15T10:00:00Z", IST).utcoffset() == timedelta(0)
    assert (
        parse_start("2026-12-15 10:00", IST).isoformat() == "2026-12-15T10:00:00+05:30"
    )
