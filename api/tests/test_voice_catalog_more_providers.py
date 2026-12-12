"""Live voice lists added by the fork for more TTS providers.

Every provider is mocked; no real request leaves the test.
"""

import json

import httpx
import pytest

from api.services.configuration import voice_catalog
from api.tests.test_voice_catalog import (  # noqa: F401  (pytest fixtures)
    client,
    connection,
    mps_not_used,
    upstream,
)

KEY = "private-elevenlabs-key"


def _use(connection, provider, settings=None, credentials=None):
    connection.provider = provider
    connection.connection_settings = settings or {}
    if credentials is not None:
        connection.credentials = credentials


async def _voices(provider, **kwargs):
    response = await voice_catalog.get_connection_voices(
        provider, 42, "elevenlabs-connection", **kwargs
    )
    return response.voices


@pytest.mark.asyncio
async def test_google_lists_chirp3_hd_voices_with_api_key(connection, upstream):
    _use(connection, "google", {"location": "us"})
    requests = upstream(
        lambda request: httpx.Response(
            200,
            json={
                "voices": [
                    {
                        "name": "hi-IN-Chirp3-HD-Aoede",
                        "languageCodes": ["hi-IN"],
                        "ssmlGender": "FEMALE",
                    },
                    {"name": "hi-IN-Wavenet-A", "languageCodes": ["hi-IN"]},
                ]
            },
        )
    )
    voices = await _voices("google", language="hi-IN")
    assert [v.voice_id for v in voices] == ["hi-IN-Chirp3-HD-Aoede"]
    assert voices[0].name == "Aoede"
    assert voices[0].gender == "female"
    assert voices[0].language == "hi-IN"
    request = requests[0]
    assert request.url.host == "us-texttospeech.googleapis.com"
    assert request.url.params["languageCode"] == "hi-IN"
    assert request.headers["x-goog-api-key"] == KEY


@pytest.mark.asyncio
async def test_google_uses_service_account_token(connection, upstream, monkeypatch):
    from api.services.configuration import model_catalog

    _use(connection, "google", {}, {"credentials": '{"type": "service_account"}'})
    monkeypatch.setattr(model_catalog, "_vertex_token", lambda creds: "sa-token")
    requests = upstream(lambda request: httpx.Response(200, json={"voices": []}))
    assert await _voices("google") == []
    assert requests[0].url.host == "texttospeech.googleapis.com"
    assert requests[0].headers["Authorization"] == "Bearer sa-token"
    assert "x-goog-api-key" not in requests[0].headers


@pytest.mark.asyncio
async def test_azure_uses_region_and_filters_language(connection, upstream):
    _use(connection, "azure_speech", {"region": "centralindia"})
    requests = upstream(
        lambda request: httpx.Response(
            200,
            json=[
                {
                    "ShortName": "hi-IN-SwaraNeural",
                    "DisplayName": "Swara",
                    "Gender": "Female",
                    "Locale": "hi-IN",
                    "LocaleName": "Hindi (India)",
                    "VoiceType": "Neural",
                },
                {
                    "ShortName": "en-US-AvaNeural",
                    "DisplayName": "Ava",
                    "Gender": "Female",
                    "Locale": "en-US",
                },
            ],
        )
    )
    voices = await _voices("azure_speech", language="hi")
    assert [v.voice_id for v in voices] == ["hi-IN-SwaraNeural"]
    assert voices[0].description == "Hindi (India) • Neural"
    assert (
        str(requests[0].url)
        == "https://centralindia.tts.speech.microsoft.com/cognitiveservices/voices/list"
    )
    assert requests[0].headers["Ocp-Apim-Subscription-Key"] == KEY


@pytest.mark.asyncio
async def test_azure_rejects_unsafe_region(connection, upstream):
    from fastapi import HTTPException

    _use(connection, "azure_speech", {"region": "evil.com/x"})
    requests = upstream(lambda request: pytest.fail("must not call out"))
    with pytest.raises(HTTPException) as exc:
        await _voices("azure_speech")
    assert exc.value.status_code == 502
    assert requests == []


@pytest.mark.asyncio
async def test_inworld_pages_with_basic_auth(connection, upstream):
    _use(connection, "inworld")

    def handler(request):
        if "pageToken" not in request.url.params:
            return httpx.Response(
                200,
                json={
                    "voices": [
                        {"voiceId": "Ashley", "displayName": "Ashley", "langCode": "en"}
                    ],
                    "nextPageToken": "p2",
                },
            )
        return httpx.Response(
            200,
            json={
                "voices": [
                    {"voiceId": "Riya", "languageCode": "hi", "tags": ["female"]}
                ]
            },
        )

    requests = upstream(handler)
    voices = await _voices("inworld")
    assert {v.voice_id for v in voices} == {"Ashley", "Riya"}
    assert next(v for v in voices if v.voice_id == "Riya").gender == "female"
    assert requests[0].headers["Authorization"] == f"Basic {KEY}"
    assert requests[0].url.host == "api.inworld.ai"
    assert len(requests) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "model,pool",
    [
        ("lightning_v3.1", "lightning-v3.1"),
        ("lightning_v3.1_pro", "lightning-v3.1-pro"),
        (None, "lightning-v3.1-pro"),
    ],
)
async def test_smallest_lists_the_models_voice_pool(model, pool, connection, upstream):
    _use(connection, "smallest")
    requests = upstream(
        lambda request: httpx.Response(
            200,
            json={
                "voices": [
                    {
                        "voiceId": "aditi",
                        "displayName": "Aditi",
                        "tags": {
                            "language": ["hindi", "english"],
                            "gender": "female",
                            "accent": "indian",
                        },
                    },
                    {"voiceId": "zara", "tags": {"language": ["arabic"]}},
                ]
            },
        )
    )
    voices = await _voices("smallest", model=model, language="hi")
    assert [v.voice_id for v in voices] == ["aditi"]
    assert voices[0].accent == "indian"
    assert str(requests[0].url) == f"https://api.smallest.ai/waves/v1/{pool}/get_voices"
    assert requests[0].headers["Authorization"] == f"Bearer {KEY}"


@pytest.mark.asyncio
async def test_minimax_posts_on_connection_host(connection, upstream):
    _use(connection, "minimax", {"base_url": "https://api.minimaxi.com/v1/t2a_v2"})
    requests = upstream(
        lambda request: httpx.Response(
            200,
            json={
                "system_voice": [
                    {
                        "voice_id": "Hindi_Female_1",
                        "voice_name": "Hindi Female",
                        "description": ["calm"],
                    }
                ],
                "voice_cloning": [{"voice_id": "my_clone"}],
                "voice_generation": None,
            },
        )
    )
    voices = await _voices("minimax")
    assert {v.voice_id for v in voices} == {"Hindi_Female_1", "my_clone"}
    assert str(requests[0].url) == "https://api.minimaxi.com/v1/get_voice"
    assert requests[0].method == "POST"
    assert json.loads(requests[0].content) == {"voice_type": "all"}


@pytest.mark.asyncio
async def test_camb_maps_gender_and_ids(connection, upstream):
    _use(connection, "camb")
    requests = upstream(
        lambda request: httpx.Response(
            200,
            json=[
                {"id": 147320, "voice_name": "Ravi", "gender": 1, "language": "hi-in"}
            ],
        )
    )
    voices = await _voices("camb", language="hi")
    assert voices[0].voice_id == "147320"
    assert voices[0].gender == "male"
    assert requests[0].headers["x-api-key"] == KEY


@pytest.mark.asyncio
async def test_speechify_filters_by_model_and_language(connection, upstream):
    _use(connection, "speechify")
    requests = upstream(
        lambda request: httpx.Response(
            200,
            json=[
                {
                    "id": "kristy",
                    "display_name": "Kristy",
                    "gender": "female",
                    "locale": "en-US",
                    "models": [
                        {
                            "name": "simba-multilingual",
                            "languages": [{"locale": "hi-IN"}],
                        }
                    ],
                },
                {
                    "id": "george",
                    "models": [
                        {"name": "simba-english", "languages": [{"locale": "en-US"}]}
                    ],
                },
            ],
        )
    )
    voices = await _voices("speechify", model="simba-multilingual", language="hi")
    assert [v.voice_id for v in voices] == ["kristy"]
    assert requests[0].headers["Authorization"] == f"Bearer {KEY}"


@pytest.mark.asyncio
async def test_murf_lists_falcon_voices_from_main_host(connection, upstream):
    _use(connection, "murf", {"base_url": "https://global.api.murf.ai"})
    requests = upstream(
        lambda request: httpx.Response(
            200,
            json=[
                {
                    "voiceId": "hi-IN-kabir",
                    "displayName": "Kabir",
                    "locale": "hi-IN",
                    "supportedLocales": {"hi-IN": {}, "en-IN": {}},
                    "gender": "Male",
                }
            ],
        )
    )
    voices = await _voices("murf", language="en-IN")
    assert voices[0].voice_id == "hi-IN-kabir"
    assert voices[0].gender == "male"
    assert requests[0].url.host == "api.murf.ai"
    assert requests[0].url.params["model"] == "falcon-2.1"
    assert requests[0].headers["api-key"] == KEY


@pytest.mark.asyncio
async def test_ultravox_follows_only_its_own_next_links(connection, upstream):
    _use(connection, "ultravox_realtime")

    def handler(request):
        if request.url.params.get("cursor") is None:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"voiceId": "v1", "name": "Riya", "primaryLanguage": "hi"}
                    ],
                    "next": "https://api.ultravox.ai/api/voices?cursor=2",
                },
            )
        return httpx.Response(
            200,
            json={
                "results": [{"voiceId": "v2", "name": "Mark"}],
                "next": "https://evil.example/api/voices?cursor=3",
            },
        )

    requests = upstream(handler)
    voices = await _voices("ultravox_realtime")
    assert {v.voice_id for v in voices} == {"v1", "v2"}
    assert len(requests) == 2
    assert all(r.url.host == "api.ultravox.ai" for r in requests)
    assert requests[0].headers["X-API-Key"] == KEY


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "provider",
    [
        "google",
        "azure_speech",
        "inworld",
        "smallest",
        "minimax",
        "camb",
        "speechify",
        "murf",
        "ultravox_realtime",
    ],
)
async def test_new_providers_route_and_bad_keys_are_safe(
    provider, connection, upstream, client
):
    _use(connection, provider)
    upstream(lambda request: httpx.Response(401, json={"error": KEY}))
    response = await client.get(
        f"/user/configurations/voices/{provider}",
        params={"provider_connection_uuid": connection.uuid},
    )
    assert response.status_code == 400
    assert KEY not in response.text


@pytest.mark.asyncio
async def test_speechify_unknown_model_name_shows_every_voice(connection, upstream):
    _use(connection, "speechify")
    upstream(
        lambda request: httpx.Response(
            200,
            json={
                "voices": [
                    {"id": "a", "models": [{"name": "simba-english"}]},
                    {"id": "b", "models": [{"name": "simba-multilingual"}]},
                ],
                "has_more": False,
            },
        )
    )
    voices = await _voices("speechify", model="simba-3.2")
    assert {v.voice_id for v in voices} == {"a", "b"}


@pytest.mark.asyncio
async def test_rime_arcana_shows_coda_voices_after_retirement(connection, upstream):
    _use(connection, "rime")
    upstream(
        lambda request: httpx.Response(
            200,
            json={
                "coda": {"eng": ["astra"], "nld": ["daan"]},
                "mistv3": {"eng": ["cove"]},
            },
        )
    )
    assert [v.voice_id for v in await _voices("rime", model="arcana")] == [
        "astra",
        "daan",
    ]
    assert [v.voice_id for v in await _voices("rime", model="coda", language="nl")] == [
        "daan"
    ]
    assert [v.voice_id for v in await _voices("rime", model="mistv3")] == ["cove"]
