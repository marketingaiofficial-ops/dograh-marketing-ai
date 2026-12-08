"""Every model and language the UI offers must build a real Pipecat service.

For each provider in the registry this builds the backend service for every
listed model, and for every language listed for that model, through the same
factory functions a call uses. Credentials are fake and nothing connects to the
network, so a failure here means the backend would reject a choice the UI lets
a user save.
"""

import asyncio
import json
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from api.services.configuration.registry import REGISTRY, ServiceType
from api.services.pipecat import service_factory as sf
from api.services.pipecat.audio_config import AudioConfig

_PEM = (
    rsa.generate_private_key(public_exponent=65537, key_size=2048)
    .private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    .decode()
)

FAKE_CREDENTIALS = {
    "api_key": "test-key",
    "credentials": json.dumps(
        {
            "type": "service_account",
            "project_id": "p",
            "private_key_id": "x",
            "private_key": _PEM,
            "client_email": "a@p.iam.gserviceaccount.com",
            "client_id": "1",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    ),
    "aws_access_key": "AKIA",
    "aws_secret_key": "s",
}

BUILDERS = {
    ServiceType.STT: lambda uc, audio: sf.create_stt_service(uc, audio),
    ServiceType.TTS: lambda uc, audio: sf.create_tts_service(uc, audio),
    ServiceType.LLM: lambda uc, audio: sf.create_llm_service(uc),
    ServiceType.REALTIME: lambda uc, audio: sf.create_realtime_llm_service(uc, audio),
}


def _resolve(schema, prop):
    if "$ref" in prop:
        return schema.get("$defs", {}).get(prop["$ref"].split("/")[-1], prop)
    return prop


def _options(field, model):
    per_model = field.get("model_options", {})
    if model in per_model:
        return list(per_model[model])
    return [str(v) for v in (field.get("enum") or field.get("examples") or [])]


def _cases(config_cls):
    schema = config_cls.model_json_schema(mode="validation")
    props = schema.get("properties", {})
    base = {k: v for k, v in FAKE_CREDENTIALS.items() if k in props}
    for req in schema.get("required", []):
        if req in base or req == "provider":
            continue
        examples = _options(_resolve(schema, props[req]), None)
        if examples:
            base[req] = examples[0]
        else:
            base[req] = (
                "https://example.com" if req in ("endpoint", "base_url") else "x"
            )

    models = _options(_resolve(schema, props.get("model", {})), None) or [None]
    language_field = (
        _resolve(schema, props["language"]) if "language" in props else None
    )
    for model in models:
        languages = (_options(language_field, model) if language_field else []) or [
            None
        ]
        for language in languages:
            data = dict(base)
            if model is not None:
                data["model"] = model
            if language is not None:
                data["language"] = language
            yield model, language, data


PROVIDERS = [
    pytest.param(role, config_cls, id=f"{role.name.lower()}-{provider}")
    for role in BUILDERS
    for provider, config_cls in REGISTRY[role].items()
]


@pytest.mark.parametrize("role,config_cls", PROVIDERS)
def test_every_listed_model_and_language_builds(role, config_cls):
    audio = AudioConfig(transport_in_sample_rate=8000, transport_out_sample_rate=8000)
    failures = []

    async def build_all():
        for model, language, data in _cases(config_cls):
            try:
                cfg = config_cls.model_validate(data)
                user_config = SimpleNamespace(
                    **{role.name.lower(): cfg, "llm_fallback": None}
                )
                BUILDERS[role](user_config, audio)
            except Exception as exc:  # noqa: BLE001 - collect every failure
                failures.append((model, language, f"{type(exc).__name__}: {exc}"[:200]))

    asyncio.run(build_all())
    assert not failures, failures[:10]
