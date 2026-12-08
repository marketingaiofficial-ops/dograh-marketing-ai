from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes.public_agent import TriggerCallResponse
from api.routes.public_agent_ghl import build_trigger_request_from_ghl, router

GHL_PAYLOAD = {
    "contact_id": "c-123",
    "first_name": "Asha",
    "last_name": "Rao",
    "full_name": "Asha Rao",
    "email": "asha@example.com",
    "phone": "+919800000000",
    "tags": "lead",
    "location": {"id": "loc-1", "name": "Shop"},
    "customData": {"api_key": "secret-key", "source": "contact_form"},
}


def _client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


@pytest.fixture
def initiate():
    mock = AsyncMock(
        return_value=TriggerCallResponse(
            status="initiated", workflow_run_id=7, workflow_run_name="WR-7"
        )
    )
    with patch("api.routes.public_agent_ghl._initiate_call", new=mock):
        yield mock


def test_builds_request_from_standard_ghl_payload():
    request, api_key = build_trigger_request_from_ghl(GHL_PAYLOAD)
    assert api_key == "secret-key"
    assert request.phone_number == "+919800000000"
    assert request.initial_context == {
        "first_name": "Asha",
        "last_name": "Rao",
        "full_name": "Asha Rao",
        "email": "asha@example.com",
        "ghl_contact_id": "c-123",
        "ghl_location_id": "loc-1",
        "source": "contact_form",
    }
    assert request.telephony_configuration_id is None
    assert request.model_overrides is None


def test_custom_phone_number_overrides_contact_phone():
    payload = {**GHL_PAYLOAD, "customData": {"phone_number": " +911111 "}}
    request, api_key = build_trigger_request_from_ghl(payload)
    assert request.phone_number == "+911111"
    assert api_key is None
    assert "phone_number" not in request.initial_context


@pytest.mark.parametrize("use_test", [False, True])
def test_route_uses_custom_data_key_and_draft_flag(initiate, use_test):
    path = "/public/agent/ghl/test/abc" if use_test else "/public/agent/ghl/abc"
    resp = _client().post(path, json=GHL_PAYLOAD)
    assert resp.status_code == 200, resp.text
    assert resp.json()["workflow_run_id"] == 7
    args, kwargs = initiate.call_args
    assert args[0] == "abc"
    assert args[2] == "secret-key"
    assert kwargs["use_draft"] is use_test
    assert "api_key" not in args[1].initial_context


def test_header_key_wins_over_custom_data(initiate):
    resp = _client().post(
        "/public/agent/ghl/abc", json=GHL_PAYLOAD, headers={"X-API-Key": "hdr"}
    )
    assert resp.status_code == 200
    assert initiate.call_args.args[2] == "hdr"


def test_missing_key_is_401_and_no_call(initiate):
    payload = {**GHL_PAYLOAD, "customData": {}}
    resp = _client().post("/public/agent/ghl/abc", json=payload)
    assert resp.status_code == 401
    initiate.assert_not_called()


def test_missing_phone_is_422_and_no_call(initiate):
    payload = {k: v for k, v in GHL_PAYLOAD.items() if k != "phone"}
    resp = _client().post("/public/agent/ghl/abc", json=payload)
    assert resp.status_code == 422
    initiate.assert_not_called()


def test_non_scalar_custom_data_is_dropped():
    payload = {**GHL_PAYLOAD, "customData": {"api_key": "k", "nested": {"a": 1}}}
    request, _ = build_trigger_request_from_ghl(payload)
    assert "nested" not in request.initial_context
