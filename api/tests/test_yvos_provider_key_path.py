"""YourVoiceOS (fork): which key and which server a call really uses.

The requests are captured just before they leave the process, so these tests
show the real host and the real key header without contacting any provider.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from urllib.parse import urlparse

import httpx
import pytest
from pipecat.processors.aggregators.llm_context import LLMContext

from api.services.configuration.registry import ServiceProviders
from api.services.pipecat.service_factory import (
    create_llm_service,
    create_stt_service,
    create_tts_service,
)
from api.services.quota_service import authorize_workflow_run_start
from api.services.yvos import platform_keys
from api.tests.test_yvos_costs import _client, _make_user, _sel

PLATFORM_SARVAM = "sk_platform_sarvam_0123456789"
PLATFORM_GOOGLE = "AIzaPlatformGoogle0123456789abcdefghijk"
CUSTOMER_SARVAM = "sk_customer_sarvam_0123456789"
DOGRAH = "dgr_service_key_0123456789"
SECRET_HEADERS = {"authorization", "x-goog-api-key", "api-subscription-key"}


class _Stopped(Exception):
    """Raised instead of sending, once the request has been recorded."""


@pytest.fixture
def wire(monkeypatch):
    """Record (host, key) of every outgoing provider request; send nothing."""
    sent: list[tuple[str, str]] = []

    def record(url, headers):
        keys = {
            str(value).removeprefix("Bearer ")
            for name, value in dict(headers or {}).items()
            if name.lower() in SECRET_HEADERS
        }
        sent.append((urlparse(str(url)).hostname, ",".join(sorted(keys))))
        raise _Stopped

    real_send = httpx.AsyncClient.send

    async def send(self, request, **kwargs):
        if request.url.host == "test":  # our own API under test
            return await real_send(self, request, **kwargs)
        record(request.url, request.headers)

    async def send2(self, request, **kwargs):  # the OpenAI SDK's own client
        record(request.url, request.headers)

    async def aiohttp_request(self, method, url, **kwargs):
        record(url, {**self.headers, **(kwargs.get("headers") or {})})

    def ws(url, **kwargs):
        record(url, kwargs.get("extra_headers") or kwargs.get("additional_headers"))

    import aiohttp
    import httpx2
    import sarvamai.speech_to_text_streaming.client as sarvam_stt
    from pipecat.services import websocket_service

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr(httpx2.AsyncClient, "send", send2)
    monkeypatch.setattr(aiohttp.ClientSession, "_request", aiohttp_request)
    monkeypatch.setattr(sarvam_stt, "websockets_client_connect", ws)
    monkeypatch.setattr(websocket_service, "websocket_connect", ws, raising=False)
    return sent


async def _attempt(awaitable):
    try:
        await awaitable
    except Exception:  # noqa: BLE001, S110 - the capture stops every request
        pass


async def _speak_listen_think(config, wire):
    """Open the three connections of a call; returns {role: (host, key)}."""
    audio = SimpleNamespace(
        transport_in_sample_rate=8000,
        transport_out_sample_rate=8000,
        pipeline_sample_rate=8000,
    )
    out = {}

    async def quiet(*_args, **_kwargs):
        return None

    async def one(role, service, connect):
        service.push_error = quiet
        service._call_event_handler = quiet
        start = len(wire)
        await _attempt(connect(service))
        assert len(wire) > start, f"{role} sent nothing"
        assert len(set(wire[start:])) == 1
        out[role] = wire[start]

    context = LLMContext([{"role": "user", "content": "hello"}])
    await one(
        "llm",
        create_llm_service(config),
        lambda service: service.run_inference(context),
    )
    await one(
        "stt",
        create_stt_service(config, audio),
        lambda service: getattr(service, "_connect_websocket", service._connect)(),
    )
    await one(
        "tts",
        create_tts_service(config, audio),
        lambda service: service._connect_websocket(),
    )
    return out


def _spec(llm, speech):
    return {
        "version": 3,
        "mode": "pipeline",
        "llm": _sel(llm),
        "stt": _sel(speech),
        "tts": _sel(speech),
    }


async def _connection(db, org, provider, key, name=None):
    return await db.create_provider_connection(
        org.id,
        name=name or provider,
        provider=provider,
        credentials={"api_key": key},
        connection_settings={},
    )


async def _platform_customer(db, slug):
    """A customer on the platform's keys, exactly as the billing sweep sets up."""
    admin, admin_org = await _make_user(db, f"{slug}_admin", superuser=True)
    sarvam = await _connection(db, admin_org, "sarvam", PLATFORM_SARVAM)
    google = await _connection(db, admin_org, "google", PLATFORM_GOOGLE)
    setup = await db.create_named_model_configuration(
        admin_org.id, name="Voice", configuration=_spec(google, sarvam)
    )
    await db.set_default_named_model_configuration(admin_org.id, setup.uuid)
    user, org = await _make_user(db, f"{slug}_cust")
    await platform_keys.share(
        admin_org.id,
        org.id,
        [sarvam.uuid, google.uuid],
        copy_default_setup=True,
        actor_user_id=admin.id,
    )
    return user, org


async def _authorized_config(db, user, org):
    """Start a call the way every entry point does; the setup it will run."""
    from api.services.configuration.run_model_configuration import (
        get_effective_ai_model_configuration_for_run,
    )

    workflow = await db.create_workflow(
        "agent", {"nodes": [], "edges": []}, user.id, org.id
    )
    run = await db.create_workflow_run(
        "call", workflow.id, "vobiz", user.id, organization_id=org.id
    )
    quota = await authorize_workflow_run_start(
        workflow_id=workflow.id, organization_id=org.id, workflow_run_id=run.id
    )
    run = await db.get_workflow_run(run.id, organization_id=org.id)
    return (
        quota,
        run,
        await get_effective_ai_model_configuration_for_run(
            organization_id=org.id, workflow_run=run
        ),
    )


async def test_customer_call_uses_the_platform_keys_and_no_dograh(db_session, wire):
    user, org = await _platform_customer(db_session, "yv_wire")
    quota, run, config = await _authorized_config(db_session, user, org)
    assert quota.has_quota
    assert wire == []  # starting the call contacted nobody, Dograh included
    used = await _speak_listen_think(config, wire)
    print("WIRE platform:", used)
    assert used == {
        "llm": ("generativelanguage.googleapis.com", PLATFORM_GOOGLE),
        "stt": ("api.sarvam.ai", PLATFORM_SARVAM),
        "tts": ("api.sarvam.ai", PLATFORM_SARVAM),
    }
    assert config.managed_service_version is None
    # What is stored on the call names the connection, never the key.
    saved = json.dumps(run.model_configuration_snapshot)
    assert PLATFORM_SARVAM not in saved and PLATFORM_GOOGLE not in saved


async def test_customer_with_an_own_key_uses_only_that_key(db_session, wire):
    user, org = await _platform_customer(db_session, "yv_wire_own")
    own = await _connection(db_session, org, "sarvam", CUSTOMER_SARVAM, "Mine")
    setup = await db_session.create_named_model_configuration(
        org.id, name="Mine", configuration=_spec(own, own)
    )
    await db_session.set_default_named_model_configuration(org.id, setup.uuid)
    _, _, config = await _authorized_config(db_session, user, org)
    used = await _speak_listen_think(config, wire)
    print("WIRE own:", used)
    assert set(used.values()) == {("api.sarvam.ai", CUSTOMER_SARVAM)}


async def test_only_a_dograh_connection_reaches_dograh(db_session, wire, monkeypatch):
    user, org = await _make_user(db_session, "yv_wire_dograh")
    dograh = await _connection(db_session, org, "dograh", DOGRAH)
    setup = await db_session.create_named_model_configuration(
        org.id, name="Dograh", configuration=_spec(dograh, dograh)
    )
    await db_session.set_default_named_model_configuration(org.id, setup.uuid)
    quota, _, config = await _authorized_config(db_session, user, org)
    print("WIRE dograh authorization:", wire, quota.has_quota)
    assert wire and set(wire) == {("services.dograh.com", DOGRAH)}
    assert config.llm.provider == ServiceProviders.DOGRAH
    used = await _speak_listen_think(config, wire)
    print("WIRE dograh:", used)
    assert set(used.values()) == {("services.dograh.com", DOGRAH)}


async def test_no_page_a_customer_can_open_shows_the_platform_key(db_session, wire):
    from api.app import app

    user, org = await _platform_customer(db_session, "yv_wire_pages")
    await _authorized_config(db_session, user, org)
    opened, skipped = 0, []
    async with _client(user) as client:
        paths = sorted(
            path
            for path, methods in app.openapi()["paths"].items()
            if "get" in methods and "{" not in path
        )
        for path in paths:
            try:
                response = await client.get(path)
            except Exception as exc:  # noqa: BLE001 - e.g. storage is not running
                skipped.append((path, type(exc).__name__))
                continue
            opened += response.status_code == 200
            assert PLATFORM_SARVAM not in response.text, path
            assert PLATFORM_GOOGLE not in response.text, path
        for row in (
            await client.get("/api/v1/model-connections/provider-connections")
        ).json():
            assert row["configured_credentials"] == ["api_key"]
            for method, suffix, body in (
                (
                    "PATCH",
                    "",
                    {"connection_settings": {"base_url": "https://evil.test"}},
                ),
                ("DELETE", "", None),
                ("POST", "/restore", None),
            ):
                blocked = await client.request(
                    method,
                    f"/api/v1/model-connections/provider-connections/{row['uuid']}{suffix}",
                    json=body,
                )
                assert blocked.status_code == 403
        admin = await client.get("/api/v1/yvos/admin/platform-keys/sources")
        assert admin.status_code == 403
    print(f"PAGES tried={len(paths)} opened={opened} skipped={skipped}")
    assert opened > 20


def test_failover_exists_for_the_llm_only():
    from api.schemas.model_connections import ModelConfigurationSpec

    fields = set(ModelConfigurationSpec.model_fields)
    print("FALLBACK fields:", [f for f in fields if "fallback" in f])
    assert {f for f in fields if "fallback" in f} == {"llm_fallback"}
