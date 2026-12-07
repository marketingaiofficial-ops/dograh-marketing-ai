from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import HTTPException
from pipecat.services.sarvam.llm import SarvamLLMService as RealSarvamLLMService

from api.services.configuration import model_catalog
from api.services.configuration.registry import ServiceProviders
from api.services.pipecat.service_factory import (
    _migrate_retired_openai_chat_model,
    create_llm_service_from_provider,
)

HttpClient = httpx.AsyncClient


@pytest.fixture(autouse=True)
def clear_cache():
    model_catalog._cache.clear()
    yield
    model_catalog._cache.clear()


@pytest.fixture
def connection(monkeypatch):
    row = SimpleNamespace(
        uuid="conn",
        organization_id=42,
        provider="sarvam",
        credentials={"api_key": "private-key"},
        connection_settings={},
        updated_at="t1",
    )

    async def scoped_lookup(organization_id, uuid):
        if row.organization_id == organization_id and row.uuid == uuid:
            return row
        return None

    monkeypatch.setattr(
        model_catalog.db_client,
        "get_provider_connection",
        AsyncMock(side_effect=scoped_lookup),
    )
    return row


@pytest.fixture
def upstream(monkeypatch):
    requests = []

    def install(handler):
        def record(request):
            requests.append(request)
            return handler(request)

        monkeypatch.setattr(
            model_catalog.httpx,
            "AsyncClient",
            lambda **kwargs: HttpClient(
                transport=httpx.MockTransport(record), **kwargs
            ),
        )
        return requests

    return install


def _ids(response):
    return [model.model_id for model in response.models]


async def test_sarvam_lists_every_model_the_key_can_use(connection, upstream):
    requests = upstream(
        lambda request: httpx.Response(
            200,
            json={
                "object": "list",
                "data": [
                    {"id": "glm5.3", "created": 1, "owned_by": "sarvam"},
                    {"id": "sarvam-105b", "created": 1, "owned_by": "sarvam"},
                    {"id": "kimi-k3.1-pro", "created": 1, "owned_by": "sarvam"},
                    # Not runnable by Dograh's service, so not offered.
                    {"id": "sarvam-vision", "created": 1, "owned_by": "sarvam"},
                ],
            },
        )
    )

    response = await model_catalog.get_connection_models("sarvam", "llm", 42, "conn")

    assert response.source == "live"
    # Recommended order first, then the rest of the live list.
    assert _ids(response) == [
        "sarvam-105b-conversations",
        "sarvam-105b",
        "glm5.3",
        "kimi-k3.1-pro",
    ]
    assert str(requests[0].url) == "https://api.sarvam.ai/v2/models"
    assert requests[0].headers["api-subscription-key"] == "private-key"


async def test_failed_provider_request_falls_back_to_built_in_list(
    connection, upstream
):
    upstream(lambda request: httpx.Response(401, json={"error": "bad key"}))

    response = await model_catalog.get_connection_models("sarvam", "llm", 42, "conn")

    assert response.source == "static"
    assert "sarvam-105b-conversations" in _ids(response)
    assert "gemma4" in _ids(response)


async def test_provider_without_list_api_uses_built_in_list(connection, upstream):
    requests = upstream(lambda request: httpx.Response(500))

    response = await model_catalog.get_connection_models("sarvam", "stt", 42, "conn")

    assert response.source == "static"
    assert _ids(response) == ["saaras:v4", "saaras:v3"]
    assert requests == []


async def test_other_organizations_connection_is_not_found(connection, upstream):
    upstream(lambda request: httpx.Response(200, json={"data": []}))

    with pytest.raises(HTTPException) as exc:
        await model_catalog.get_connection_models("sarvam", "llm", 7, "conn")
    assert exc.value.status_code == 404


async def test_connection_must_match_provider(connection, upstream):
    with pytest.raises(HTTPException) as exc:
        await model_catalog.get_connection_models("openai", "llm", 42, "conn")
    assert exc.value.status_code == 400


async def test_live_list_is_cached_per_connection_revision(connection, upstream):
    requests = upstream(
        lambda request: httpx.Response(200, json={"data": [{"id": "gemma4"}]})
    )

    await model_catalog.get_connection_models("sarvam", "llm", 42, "conn")
    await model_catalog.get_connection_models("sarvam", "llm", 42, "conn")
    assert len(requests) == 1

    connection.updated_at = "t2"
    await model_catalog.get_connection_models("sarvam", "llm", 42, "conn")
    assert len(requests) == 2


async def test_openai_lists_are_filtered_by_role(connection, upstream):
    connection.provider = "openai"
    models = [
        "gpt-6-luna",
        "gpt-6.2-sol",
        "gpt-4.1",
        "gpt-realtime-2.1",
        "gpt-live-1.1",
        "gpt-4o-mini-tts",
        "gpt-transcribe",
        "gpt-live-transcribe",
        "whisper-1",
        "text-embedding-3-small",
        "dall-e-3",
    ]
    upstream(
        lambda request: httpx.Response(
            200, json={"data": [{"id": model} for model in models]}
        )
    )

    llm = await model_catalog.get_connection_models("openai", "llm", 42, "conn")
    realtime = await model_catalog.get_connection_models(
        "openai", "realtime", 42, "conn"
    )
    tts = await model_catalog.get_connection_models("openai", "tts", 42, "conn")
    stt = await model_catalog.get_connection_models("openai", "stt", 42, "conn")

    # gpt-6.2 accepts tools only on the Responses API, which Dograh doesn't use.
    assert _ids(llm) == ["gpt-4.1", "gpt-6-luna"]
    assert _ids(realtime) == ["gpt-realtime-2.1", "gpt-live-1.1"]
    assert _ids(tts) == ["gpt-4o-mini-tts"]
    assert _ids(stt) == ["gpt-transcribe", "whisper-1"]


async def test_google_splits_chat_and_live_models(connection, upstream):
    connection.provider = "google"
    payload = {
        "models": [
            {
                "name": "models/gemini-3.5-flash",
                "supportedGenerationMethods": ["generateContent"],
            },
            {
                "name": "models/gemini-3.8-flash-tts",
                "supportedGenerationMethods": ["generateContent"],
            },
            {
                "name": "models/gemini-4-live",
                "supportedGenerationMethods": ["bidiGenerateContent"],
            },
            {
                "name": "models/gemini-4-live-translate",
                "supportedGenerationMethods": ["bidiGenerateContent"],
            },
        ]
    }
    requests = upstream(lambda request: httpx.Response(200, json=payload))

    llm = await model_catalog.get_connection_models("google", "llm", 42, "conn")
    realtime = await model_catalog.get_connection_models(
        "google", "realtime", 42, "conn"
    )

    assert _ids(llm) == ["gemini-3.5-flash"]
    assert _ids(realtime) == ["gemini-4-live"]
    assert requests[0].headers["x-goog-api-key"] == "private-key"
    assert "private-key" not in str(requests[0].url)


async def test_without_connection_returns_built_in_list():
    response = await model_catalog.get_connection_models("openai", "llm", 42, None)
    assert response.source == "static"
    assert "gpt-6-luna" in _ids(response)
    assert "gpt-5" not in _ids(response)


class TestSarvamOpenWeightModels:
    def test_v2_model_moves_default_url_to_v2_with_light_reasoning(self):
        with patch(
            "api.services.pipecat.service_factory.SarvamLLMService"
        ) as mock_service:
            create_llm_service_from_provider(
                provider=ServiceProviders.SARVAM.value,
                model="glm5.3-flash",
                api_key="test-key",
                base_url="https://api.sarvam.ai/v1",
            )
        kwargs = mock_service.call_args.kwargs
        assert kwargs["base_url"] == "https://api.sarvam.ai/v2"
        assert kwargs["settings"].reasoning_effort == "low"

    def test_custom_proxy_url_is_kept(self):
        with patch(
            "api.services.pipecat.service_factory.SarvamLLMService"
        ) as mock_service:
            create_llm_service_from_provider(
                provider=ServiceProviders.SARVAM.value,
                model="gemma4",
                api_key="test-key",
                base_url="https://proxy.example.com/v1",
            )
        kwargs = mock_service.call_args.kwargs
        assert kwargs["base_url"] == "https://proxy.example.com/v1"

    @pytest.mark.parametrize(
        "model",
        [
            "gemma4",
            "glm5.3",
            "glm5.3-flash",
            "deepseekv4.1-flash-1017",
            "deepseekv4.1-flash-1017-interactive",
            "qwen38-27b",
            "deepseekv4-pro",
            "kimi-k3.1-pro",
        ],
    )
    def test_real_service_accepts_every_offered_model(self, model):
        service = create_llm_service_from_provider(
            provider=ServiceProviders.SARVAM.value,
            model=model,
            api_key="test-key",
        )
        assert isinstance(service, RealSarvamLLMService)
        assert str(service._client.base_url).rstrip("/") == "https://api.sarvam.ai/v2"
        assert service._check_capability_support() is None


class TestOpenAIRetiredModels:
    def test_model_moves_to_replacement_after_shutdown(self):
        assert (
            _migrate_retired_openai_chat_model("gpt-5-mini", date(2026, 12, 11))
            == "gpt-6-luna"
        )
        assert (
            _migrate_retired_openai_chat_model("gpt-5-2025-08-07", date(2026, 12, 12))
            == "gpt-6-luna"
        )

    def test_model_is_kept_before_shutdown(self):
        assert (
            _migrate_retired_openai_chat_model("gpt-5-mini", date(2026, 12, 10))
            == "gpt-5-mini"
        )
        assert _migrate_retired_openai_chat_model("gpt-4.1", date(2026, 12, 7)) == (
            "gpt-4.1"
        )

    def test_gpt6_luna_sends_reasoning_off_without_sampling(self):
        with patch(
            "api.services.pipecat.service_factory.OpenAILLMService"
        ) as mock_service:
            create_llm_service_from_provider(
                provider=ServiceProviders.OPENAI.value,
                model="gpt-6-luna",
                api_key="test-key",
                temperature=0.4,
            )
        settings = mock_service.call_args.kwargs["settings"]
        assert settings.extra == {"reasoning_effort": "none"}
        assert not isinstance(settings.temperature, float)
