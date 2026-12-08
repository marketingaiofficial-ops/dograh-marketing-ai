"""Model discovery using an organization's saved provider connection.

When a client adds their own key, the model picker should offer every model
that key can use, not only the few Dograh lists by default. Providers that
publish a list-models API are asked live with the connection's key; every
other provider, and any failed request, falls back to the static list in the
registry. Live lists are filtered to the role (an LLM picker never offers a
TTS model) and to the models Dograh's runtime can actually run.
"""

import asyncio
import time
from collections.abc import Callable, Iterable
from random import choice
from typing import Any

import httpx
from fastapi import HTTPException
from loguru import logger

from api.db import db_client
from api.schemas.model_catalog import ModelInfo, ModelsResponse
from api.services.configuration.options.deepgram import DEEPGRAM_DEFAULT_BASE_URL
from api.services.configuration.options.sarvam import (
    SARVAM_RUNTIME_LLM_MODELS,
)
from api.services.configuration.registry import (
    ServiceType,
    get_service_configuration,
)
from api.services.configuration.voice_catalog_adapters import _catalog_url
from api.utils.url_security import validate_user_configured_service_url

ROLES = ("llm", "stt", "tts", "realtime", "embeddings")
CACHE_TTL_SECONDS = 600
_cache: dict[tuple, tuple[float, list[ModelInfo]]] = {}

# Words that mark an OpenAI-style model id as something other than a chat model.
_NON_CHAT = (
    "audio",
    "babbage",
    "computer-use",
    "dall-e",
    "davinci",
    "embed",
    "guard",
    "image",
    "live",
    "moderation",
    "orpheus",
    "realtime",
    "safeguard",
    "search",
    "sora",
    "transcribe",
    "translate",
    "tts",
    "whisper",
)


# These accept function tools only on the Responses API. Dograh's OpenAI LLM
# uses Chat Completions with workflow tools, so offering them would fail calls.
# https://developers.openai.com/api/docs/models/gpt-6.1-terra
_OPENAI_RESPONSES_ONLY_TOOLS = ("gpt-6.1-", "gpt-6.2-")


def _has_any(model_id: str, words: Iterable[str]) -> bool:
    lowered = model_id.lower()
    return any(word in lowered for word in words)


def _openai_role_filter(role: str) -> Callable[[str], bool]:
    if role == "llm":
        return lambda m: (
            m.startswith(("gpt-", "o1", "o3", "o4", "chatgpt-"))
            and not _has_any(m, _NON_CHAT)
            and not m.startswith(_OPENAI_RESPONSES_ONLY_TOOLS)
        )
    if role == "realtime":
        return lambda m: (
            ("realtime" in m or m.startswith("gpt-live"))
            and not _has_any(m, ("transcribe", "translate", "whisper"))
        )
    if role == "tts":
        return lambda m: "tts" in m
    if role == "stt":
        # Dograh's OpenAI STT posts audio to /audio/transcriptions; streaming-
        # only realtime/live transcription models don't serve that endpoint.
        return lambda m: (
            ("transcribe" in m or "whisper" in m)
            and not _has_any(m, ("realtime", "live", "diarize"))
        )
    if role == "embeddings":
        return lambda m: "embedding" in m
    return lambda m: False


def _ids(payload: Any, key: str = "data", field: str = "id") -> list[str]:
    items = payload.get(key) if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise ValueError("Unexpected models response")
    return [
        item[field]
        for item in items
        if isinstance(item, dict) and isinstance(item.get(field), str)
    ]


async def _get(client, url, *, headers=None, params=None):
    response = await client.get(url, headers=headers or {}, params=params)
    response.raise_for_status()
    return response.json()


async def _openai_compatible(client, base_url, api_key, role, keep):
    url = _catalog_url(base_url, "/models")
    await asyncio.to_thread(
        validate_user_configured_service_url, url, field_name="base_url"
    )
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    return [m for m in _ids(await _get(client, url, headers=headers)) if keep(m)]


async def _openai(client, base_url, api_key, role):
    # Realtime connections may store a wss:// URL; models live on the REST API.
    if not base_url or not base_url.startswith(("http://", "https://")):
        base_url = "https://api.openai.com/v1"
    return await _openai_compatible(
        client, base_url, api_key, role, _openai_role_filter(role)
    )


async def _groq(client, base_url, api_key, role):
    return await _openai_compatible(
        client,
        base_url or "https://api.groq.com/openai/v1",
        api_key,
        role,
        lambda m: not _has_any(m, _NON_CHAT),
    )


async def _chat_compatible(client, base_url, api_key, role):
    """OpenAI-compatible hosts that serve chat models from GET {base}/models."""
    return await _openai_compatible(
        client, base_url, api_key, role, lambda m: not _has_any(m, _NON_CHAT)
    )


async def _openrouter(client, base_url, api_key, role):
    url = _catalog_url(base_url or "https://openrouter.ai/api/v1", "/models")
    await asyncio.to_thread(
        validate_user_configured_service_url, url, field_name="base_url"
    )
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    payload = await _get(client, url, headers=headers)
    models = []
    for item in payload.get("data", []) if isinstance(payload, dict) else []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        outputs = (item.get("architecture") or {}).get("output_modalities") or ["text"]
        if "text" in outputs:
            models.append(item["id"])
    return models


async def _google(client, base_url, api_key, role):
    # AI Studio lists every model the key can use with its supported methods.
    # Live (realtime) models are the ones that accept bidiGenerateContent.
    models: list[str] = []
    page_token = None
    for _ in range(10):
        params = {"pageSize": 1000}
        if page_token:
            params["pageToken"] = page_token
        payload = await _get(
            client,
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": api_key},
            params=params,
        )
        for item in payload.get("models", []):
            name = item.get("name", "")
            methods = item.get("supportedGenerationMethods") or []
            model_id = name.removeprefix("models/")
            if not model_id:
                continue
            if (
                role == "realtime"
                and "bidiGenerateContent" in methods
                and "translate" not in model_id
            ):
                models.append(model_id)
            elif (
                role == "llm"
                and "generateContent" in methods
                and not _has_any(
                    model_id,
                    ("tts", "image", "embedding", "live", "native-audio", "veo"),
                )
            ):
                models.append(model_id)
            elif role == "embeddings" and "embedContent" in methods:
                models.append(model_id)
        page_token = payload.get("nextPageToken")
        if not page_token:
            break
    return models


async def _sarvam(client, base_url, api_key, role):
    # GET /v2/models lists the chat models this key may call, including
    # provisioned ones enabled per organisation. sarvam-105b-conversations is
    # served on /v1 only, so it never appears there.
    payload = await _get(
        client,
        "https://api.sarvam.ai/v2/models",
        headers={"api-subscription-key": api_key},
    )
    live = [m for m in _ids(payload) if m in SARVAM_RUNTIME_LLM_MODELS]
    return ["sarvam-105b-conversations", *live]


async def _elevenlabs(client, base_url, api_key, role):
    url = _catalog_url(base_url or "https://api.elevenlabs.io", "/v1/models")
    await asyncio.to_thread(
        validate_user_configured_service_url, url, field_name="base_url"
    )
    payload = await _get(client, url, headers={"xi-api-key": api_key})
    if not isinstance(payload, list):
        raise ValueError("Unexpected models response")
    return [
        item["model_id"]
        for item in payload
        if isinstance(item, dict)
        and isinstance(item.get("model_id"), str)
        and item.get("can_do_text_to_speech")
    ]


async def _deepgram(client, base_url, api_key, role):
    # GET /v1/models lists every public model with batch/streaming flags. Calls
    # stream audio, so only streaming Nova models are offered; Flux (served on
    # /v2) stays from the built-in list.
    url = _catalog_url(base_url or DEEPGRAM_DEFAULT_BASE_URL, "/v1/models")
    await asyncio.to_thread(
        validate_user_configured_service_url, url, field_name="base_url"
    )
    payload = await _get(client, url, headers={"Authorization": f"Token {api_key}"})
    return [
        item["canonical_name"]
        for item in payload.get("stt", [])
        if isinstance(item, dict)
        and item.get("streaming")
        and str(item.get("canonical_name", "")).startswith(("nova-3", "nova-2"))
    ]


async def _soniox(client, base_url, api_key, role):
    payload = await _get(
        client,
        "https://api.soniox.com/v1/models",
        headers={"Authorization": f"Bearer {api_key}"},
    )
    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        raise ValueError("Unexpected models response")
    return [
        item["id"]
        for item in models
        if isinstance(item, dict) and str(item.get("id", "")).startswith("stt-rt-")
    ]


async def _ultravox(client, base_url, api_key, role):
    models: list[str] = []
    url: str | None = "https://api.ultravox.ai/api/models"
    for _ in range(10):
        if not url or not url.startswith("https://api.ultravox.ai/"):
            break
        payload = await _get(client, url, headers={"X-API-Key": api_key})
        models += [
            item["name"]
            for item in payload.get("results", [])
            if isinstance(item, dict) and isinstance(item.get("name"), str)
        ]
        url = payload.get("next")
    return models


def _bedrock_models(fields: dict) -> list[str]:
    import boto3

    client = boto3.client(
        "bedrock",
        region_name=fields.get("aws_region") or "us-east-1",
        aws_access_key_id=fields["aws_access_key"],
        aws_secret_access_key=fields["aws_secret_key"],
    )
    text = {}
    for item in client.list_foundation_models(byOutputModality="TEXT")[
        "modelSummaries"
    ]:
        if item.get("modelLifecycle", {}).get("status") == "LEGACY":
            continue
        if not item.get("responseStreamingSupported"):
            continue
        text[item["modelId"]] = item.get("inferenceTypesSupported") or []
    models = [m for m, kinds in text.items() if "ON_DEMAND" in kinds]
    # Most newer models run only through a cross-region inference profile,
    # e.g. "us.anthropic.claude-...". Offer the profiles of text models.
    token = None
    for _ in range(10):
        kwargs = {"typeEquals": "SYSTEM_DEFINED", "maxResults": 1000}
        if token:
            kwargs["nextToken"] = token
        page = client.list_inference_profiles(**kwargs)
        for profile in page.get("inferenceProfileSummaries", []):
            profile_id = profile.get("inferenceProfileId", "")
            if profile_id.split(".", 1)[-1] in text:
                models.append(profile_id)
        token = page.get("nextToken")
        if not token:
            break
    return models


async def _bedrock(client, fields, role):
    if not fields.get("aws_access_key") or not fields.get("aws_secret_key"):
        return []
    return await asyncio.to_thread(_bedrock_models, fields)


def _vertex_token(credentials: str | None) -> str:
    import json

    import google.auth
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    scopes = ["https://www.googleapis.com/auth/cloud-platform"]
    if credentials:
        creds = service_account.Credentials.from_service_account_info(
            json.loads(credentials), scopes=scopes
        )
    else:
        creds, _ = google.auth.default(scopes=scopes)
    creds.refresh(Request())
    return creds.token


async def _vertex(client, fields, role):
    # Model Garden lists Google's publisher models; keep Gemini chat models
    # for LLM, and Live models (sent as "google/<id>") for realtime.
    project_id = fields.get("project_id")
    if not project_id:
        return []
    token = await asyncio.to_thread(_vertex_token, fields.get("credentials"))
    location = fields.get("location") or "global"
    host = (
        "aiplatform.googleapis.com"
        if location == "global"
        else f"{location}-aiplatform.googleapis.com"
    )
    headers = {"Authorization": f"Bearer {token}", "x-goog-user-project": project_id}
    models: list[str] = []
    page_token = None
    for _ in range(10):
        params = {"pageSize": 200, "listAllVersions": "false"}
        if page_token:
            params["pageToken"] = page_token
        payload = await _get(
            client,
            f"https://{host}/v1beta1/publishers/google/models",
            headers=headers,
            params=params,
        )
        for item in payload.get("publisherModels", []):
            model_id = str(item.get("name", "")).rsplit("/", 1)[-1]
            if not model_id.startswith("gemini") or item.get("launchStage") in (
                "DEPRECATED",
                "EXPERIMENTAL",
            ):
                continue
            is_live = _has_any(model_id, ("live", "native-audio"))
            if role == "realtime" and is_live and "transcribe" not in model_id:
                models.append(f"google/{model_id}")
            elif (
                role == "llm"
                and not is_live
                and not _has_any(
                    model_id, ("tts", "image", "embedding", "veo", "transcribe")
                )
            ):
                models.append(model_id)
        page_token = payload.get("nextPageToken")
        if not page_token:
            break
    return models


async def _speaches(client, base_url, api_key, role):
    """Self-hosted Speaches lists its installed models with a task per model."""
    url = _catalog_url(base_url, "/models")
    await asyncio.to_thread(
        validate_user_configured_service_url, url, field_name="base_url"
    )
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    payload = await _get(client, url, headers=headers)
    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise ValueError("Unexpected models response")
    wanted = {
        "stt": "automatic-speech-recognition",
        "tts": "text-to-speech",
    }.get(role)
    models = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        task = item.get("task")
        if wanted is None:
            if task is None and not _has_any(item["id"], _NON_CHAT):
                models.append(item["id"])
        elif task == wanted:
            models.append(item["id"])
    return models


# (provider, role) -> live adapter. Anything missing uses the static list.
LIVE_CATALOGS = {
    ("openai", "llm"): _openai,
    ("openai", "realtime"): _openai,
    ("openai", "tts"): _openai,
    ("openai", "stt"): _openai,
    ("openai", "embeddings"): _openai,
    ("groq", "llm"): _groq,
    ("openrouter", "llm"): _openrouter,
    ("atlascloud", "llm"): _chat_compatible,
    ("huggingface", "llm"): _chat_compatible,
    ("google", "llm"): _google,
    ("google", "realtime"): _google,
    ("sarvam", "llm"): _sarvam,
    ("elevenlabs", "tts"): _elevenlabs,
    ("deepgram", "stt"): _deepgram,
    ("soniox", "stt"): _soniox,
    ("ultravox_realtime", "realtime"): _ultravox,
    ("minimax", "llm"): _chat_compatible,
    ("speaches", "llm"): _speaches,
    ("speaches", "stt"): _speaches,
    ("speaches", "tts"): _speaches,
}

# Providers whose list needs more than an API key (cloud credentials).
CREDENTIAL_CATALOGS = {
    ("aws_bedrock", "llm"): _bedrock,
    ("google_vertex", "llm"): _vertex,
    ("google_vertex", "realtime"): _vertex,
}


def static_models(provider: str, role: str) -> list[str]:
    cls = get_service_configuration(ServiceType[role.upper()], provider)
    if cls is None:
        return []
    field = (
        cls.model_json_schema(mode="validation").get("properties", {}).get("model", {})
    )
    return [str(value) for value in field.get("examples") or []]


def _default_base_url(provider: str, role: str) -> str | None:
    cls = get_service_configuration(ServiceType[role.upper()], provider)
    field = cls.model_fields.get("base_url") if cls else None
    default = getattr(field, "default", None)
    return default if isinstance(default, str) else None


def _merge(static: list[str], live: list[str]) -> list[ModelInfo]:
    """Keep Dograh's recommended order first, then every other live model."""
    if live:
        live_set = set(live)
        ordered = [m for m in static if m in live_set]
        ordered += sorted(set(live) - set(ordered), key=str.casefold)
    else:
        ordered = list(dict.fromkeys(static))
    return [ModelInfo(model_id=model) for model in ordered]


async def get_connection_models(
    provider: str,
    role: str,
    organization_id: int,
    connection_uuid: str | None,
) -> ModelsResponse:
    if role not in ROLES:
        raise HTTPException(status_code=400, detail="Unknown model role")
    if get_service_configuration(ServiceType[role.upper()], provider) is None:
        raise HTTPException(status_code=400, detail=f"Provider does not support {role}")
    static = static_models(provider, role)
    adapter = LIVE_CATALOGS.get((provider, role))
    credential_adapter = CREDENTIAL_CATALOGS.get((provider, role))
    if (adapter is None and credential_adapter is None) or not connection_uuid:
        return ModelsResponse(
            provider=provider, role=role, models=_merge(static, []), source="static"
        )

    connection = await db_client.get_provider_connection(
        organization_id, connection_uuid
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    if connection.provider != provider:
        raise HTTPException(status_code=400, detail="Select a matching connection")

    keys = (connection.credentials or {}).get("api_key")
    api_key = choice(keys) if isinstance(keys, list) and keys else keys
    if credential_adapter is None and (
        not isinstance(api_key, str) or not api_key.strip()
    ):
        return ModelsResponse(
            provider=provider, role=role, models=_merge(static, []), source="static"
        )
    base_url = (connection.connection_settings or {}).get("base_url")
    if not base_url and adapter in (_chat_compatible, _speaches):
        base_url = _default_base_url(provider, role)

    cache_key = (
        organization_id,
        connection_uuid,
        str(getattr(connection, "updated_at", "")),
        role,
    )
    cached = _cache.get(cache_key)
    if cached and time.monotonic() - cached[0] < CACHE_TTL_SECONDS:
        return ModelsResponse(
            provider=provider, role=role, models=cached[1], source="live"
        )

    try:
        async with (
            asyncio.timeout(20),
            httpx.AsyncClient(timeout=10, follow_redirects=False) as client,
        ):
            if credential_adapter is not None:
                fields = {
                    **(connection.connection_settings or {}),
                    **(connection.credentials or {}),
                }
                live = await credential_adapter(client, fields, role)
            else:
                live = await adapter(client, base_url, api_key, role)
    except Exception as exc:  # noqa: BLE001 - provider errors fall back quietly
        # Never log provider bodies: they can echo credentials.
        logger.info(
            f"Live model list unavailable for {provider} {role}: "
            f"{type(exc).__name__}; using built-in list"
        )
        live = []

    if not live:
        return ModelsResponse(
            provider=provider, role=role, models=_merge(static, []), source="static"
        )
    models = _merge(static, live)
    _cache[cache_key] = (time.monotonic(), models)
    return ModelsResponse(provider=provider, role=role, models=models, source="live")
