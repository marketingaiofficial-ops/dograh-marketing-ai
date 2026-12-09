from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routes.public_agent import TriggerCallResponse
from api.routes.public_agent import router as public_agent_router
from api.routes.public_agent_ghl import (
    GHLWebhookCompatMiddleware,
    build_trigger_request_from_ghl,
    looks_like_ghl_webhook_payload,
    router,
)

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


# --- One link for every platform (GHLWebhookCompatMiddleware) ---------------


def _full_client():
    app = FastAPI()
    app.add_middleware(GHLWebhookCompatMiddleware, api_prefix="/api/v1")
    app.include_router(public_agent_router, prefix="/api/v1")
    app.include_router(router, prefix="/api/v1")
    return TestClient(app)


@pytest.fixture
def both_initiates():
    response = TriggerCallResponse(
        status="initiated", workflow_run_id=9, workflow_run_name="WR-9"
    )
    normal = AsyncMock(return_value=response)
    ghl = AsyncMock(return_value=response)
    with (
        patch("api.routes.public_agent._initiate_call", new=normal),
        patch("api.routes.public_agent_ghl._initiate_call", new=ghl),
    ):
        yield normal, ghl


@pytest.mark.parametrize("use_test", [False, True])
def test_normal_link_accepts_ghl_free_webhook_body(both_initiates, use_test):
    normal, ghl = both_initiates
    path = "/api/v1/public/agent/test/abc" if use_test else "/api/v1/public/agent/abc"
    resp = _full_client().post(path, json=GHL_PAYLOAD)
    assert resp.status_code == 200, resp.text
    normal.assert_not_called()
    args, kwargs = ghl.call_args
    assert args[0] == "abc"
    assert args[1].phone_number == "+919800000000"
    assert args[2] == "secret-key"
    assert kwargs["use_draft"] is use_test


def test_normal_link_ghl_body_with_header_key(both_initiates):
    _, ghl = both_initiates
    payload = {**GHL_PAYLOAD, "customData": {"source": "form"}}
    resp = _full_client().post(
        "/api/v1/public/agent/abc", json=payload, headers={"X-API-Key": "hdr"}
    )
    assert resp.status_code == 200, resp.text
    assert ghl.call_args.args[2] == "hdr"


@pytest.mark.parametrize("use_test", [False, True])
def test_normal_trigger_body_is_unchanged(both_initiates, use_test):
    normal, ghl = both_initiates
    path = "/api/v1/public/agent/test/abc" if use_test else "/api/v1/public/agent/abc"
    body = {
        "phone_number": "+911234",
        "initial_context": {"first_name": "A"},
        # Extra GHL-looking keys must not divert a normal request.
        "contact_id": "c-1",
    }
    resp = _full_client().post(path, json=body, headers={"X-API-Key": "k"})
    assert resp.status_code == 200, resp.text
    ghl.assert_not_called()
    args, kwargs = normal.call_args
    assert args[0] == "abc"
    assert args[1].phone_number == "+911234"
    assert args[1].initial_context == {"first_name": "A"}
    assert args[2] == "k"
    assert kwargs["use_draft"] is use_test


def test_normal_link_still_requires_key_header_for_normal_body(both_initiates):
    normal, ghl = both_initiates
    resp = _full_client().post(
        "/api/v1/public/agent/abc", json={"phone_number": "+911234"}
    )
    assert resp.status_code == 422
    normal.assert_not_called()
    ghl.assert_not_called()


def test_unrelated_body_is_not_diverted(both_initiates):
    normal, ghl = both_initiates
    resp = _full_client().post(
        "/api/v1/public/agent/abc", json={"foo": 1}, headers={"X-API-Key": "k"}
    )
    assert resp.status_code == 422
    normal.assert_not_called()
    ghl.assert_not_called()


def test_ghl_body_without_key_gets_401_on_normal_link(both_initiates):
    _, ghl = both_initiates
    payload = {**GHL_PAYLOAD, "customData": {}}
    resp = _full_client().post("/api/v1/public/agent/abc", json=payload)
    assert resp.status_code == 401
    ghl.assert_not_called()


def test_workflow_and_ghl_paths_are_not_rewritten():
    mw = GHLWebhookCompatMiddleware(app=None, api_prefix="/api/v1")
    assert mw._ghl_path("/api/v1/public/agent/workflow/abc") is None
    assert mw._ghl_path("/api/v1/public/agent/test/workflow/abc") is None
    assert mw._ghl_path("/api/v1/public/agent/ghl/abc") is None
    assert mw._ghl_path("/api/v1/public/agent/ghl/test/abc") is None
    assert mw._ghl_path("/api/v1/public/agent/abc") == "/api/v1/public/agent/ghl/abc"
    assert (
        mw._ghl_path("/api/v1/public/agent/test/abc")
        == "/api/v1/public/agent/ghl/test/abc"
    )


def test_looks_like_ghl_webhook_payload():
    assert looks_like_ghl_webhook_payload(GHL_PAYLOAD)
    assert looks_like_ghl_webhook_payload({"customData": {}})
    assert not looks_like_ghl_webhook_payload({"phone_number": "1", "contact_id": "c"})
    assert not looks_like_ghl_webhook_payload({"foo": 1})
    assert not looks_like_ghl_webhook_payload([1])
    assert not looks_like_ghl_webhook_payload(None)
