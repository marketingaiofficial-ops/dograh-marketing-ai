import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from websockets.protocol import State

from api.services.configuration.options import SARVAM_V4_VOICES
from api.services.configuration.registry import (
    SarvamTTSConfiguration,
    ServiceProviders,
)
from api.services.pipecat.audio_config import AudioConfig
from api.services.pipecat.sarvam_multilingual_tts import (
    SarvamMultilingualTTSService,
    base_language_for_voice,
    detect_sarvam_language,
    persona_for_language,
)
from api.services.pipecat.service_factory import create_tts_service
from pipecat.services.sarvam.tts import SarvamTTSSettings


@pytest.mark.parametrize(
    ("text", "current", "expected"),
    [
        ("નમસ્તે, હું આરિયા છું.", "hi-IN", "gu-IN"),
        ("வணக்கம், நான் ஆரியா.", "hi-IN", "ta-IN"),
        ("నమస్కారం, నేను ఆరియా.", "hi-IN", "te-IN"),
        ("নমস্কার, আমি আরিয়া।", "hi-IN", "bn-IN"),
        ("ನಮಸ್ಕಾರ, ನಾನು ಆರಿಯಾ.", "hi-IN", "kn-IN"),
        ("നമസ്കാരം, ഞാൻ ആരിയ.", "hi-IN", "ml-IN"),
        ("ਸਤ ਸ੍ਰੀ ਅਕਾਲ, ਮੈਂ ਆਰੀਆ ਹਾਂ।", "hi-IN", "pa-IN"),
        ("ନମସ୍କାର, ମୁଁ ଆରିଆ।", "hi-IN", "od-IN"),
        ("नमस्ते, मैं आरिया हूँ। आपकी क्या मदद करूँ?", "gu-IN", "hi-IN"),
        ("नमस्कार, मी आरिया आहे. मी तुम्हाला कशी मदत करू?", "hi-IN", "mr-IN"),
        ("ठीक है, धन्यवाद", "mr-IN", "mr-IN"),
        ("Sure, your meeting is at 5 PM.", "gu-IN", None),
        ("123 ... !!", "hi-IN", None),
        # Code-mixed reply in Gujarati script with English words.
        ("ઓકે, તમારી meeting કાલે 5 વાગ્યે છે.", "hi-IN", "gu-IN"),
    ],
)
def test_detect_sarvam_language(text, current, expected):
    assert detect_sarvam_language(text, current) == expected


@pytest.mark.parametrize(
    ("voice", "language", "expected"),
    [
        ("aarti_hi_customer", "hi-IN", "aarti_hi_customer"),
        ("aarti_hi_customer", "gu-IN", "pooja_gu_customer"),
        ("ishita_enhi_companion", "hi-IN", "ishita_enhi_companion"),
        ("ishita_enhi_companion", "en-IN", "ishita_enhi_companion"),
        ("ishita_enhi_companion", "mr-IN", "ishita_mr_conversational"),
        ("pooja_gu_customer", "te-IN", "pooja_te_conversation"),
        ("aarti_hi_customer", "ml-IN", "aarti_hi_customer"),
        ("aarti_hi_customer", "od-IN", "aarti_hi_customer"),
        ("aarti_hi_customer", "ta-IN", "gokul_ta_narration"),
        ("priya", "gu-IN", "priya"),
    ],
)
def test_persona_for_language(voice, language, expected):
    assert persona_for_language(voice, language, SARVAM_V4_VOICES) == expected


def test_every_fallback_persona_is_a_real_v4_voice():
    from api.services.pipecat.sarvam_multilingual_tts import V4_FALLBACK_PERSONAS

    for persona in V4_FALLBACK_PERSONAS.values():
        assert persona in SARVAM_V4_VOICES


@pytest.mark.parametrize(
    ("voice", "expected"),
    [
        ("aarti_hi_customer", "hi-IN"),
        ("ishita_enhi_companion", "hi-IN"),
        ("pooja_gu_customer", "gu-IN"),
        ("simran_en_customer", "en-IN"),
        ("priya", "hi-IN"),
    ],
)
def test_base_language_for_voice(voice, expected):
    assert base_language_for_voice(voice) == expected


def _user_config(language, model="bulbul:v4-flash", voice="aarti_hi_customer"):
    return SimpleNamespace(
        tts=SimpleNamespace(
            provider=ServiceProviders.SARVAM.value,
            api_key="test-key",
            model=model,
            voice=voice,
            language=language,
            speed=1.15,
        )
    )


def _audio_config():
    return AudioConfig(transport_in_sample_rate=8000, transport_out_sample_rate=8000)


def test_multi_is_offered_and_accepted():
    schema = SarvamTTSConfiguration.model_json_schema()["properties"]["language"]
    assert "multi" in schema["examples"]
    assert "hi-IN" in schema["examples"]
    config = SarvamTTSConfiguration(api_key="k", language="multi")
    assert config.language == "multi"


def test_factory_builds_multilingual_service_only_for_multi():
    service = create_tts_service(_user_config("multi"), _audio_config())
    assert isinstance(service, SarvamMultilingualTTSService)
    assert service._settings.language == "hi-IN"
    assert service._settings.voice == "aarti_hi_customer"
    assert service._settings.pace == 1.15


@pytest.mark.parametrize("language", ["hi-IN", "gu-IN", "en-IN", None])
def test_factory_keeps_plain_service_for_fixed_languages(language):
    with (
        patch("api.services.pipecat.service_factory.SarvamTTSService") as mock_service,
        patch(
            "api.services.pipecat.service_factory.SarvamMultilingualTTSService"
        ) as mock_multi,
    ):
        create_tts_service(_user_config(language), _audio_config())
    assert mock_service.called
    assert not mock_multi.called


class _FakeWebsocket:
    def __init__(self):
        self.state = State.OPEN
        self.sent = []

    async def send(self, message):
        self.sent.append(json.loads(message))


def _service(voice="aarti_hi_customer", model="bulbul:v4-flash"):
    service = SarvamMultilingualTTSService(
        base_voice=voice,
        available_personas=SARVAM_V4_VOICES,
        api_key="test-key",
        settings=SarvamTTSSettings(model=model, voice=voice, language="hi-IN"),
        sample_rate=8000,
    )
    service._websocket = _FakeWebsocket()

    async def _no_metrics(*_args, **_kwargs):
        return None

    service.start_tts_usage_metrics = _no_metrics
    return service


async def _speak(service, text, context_id):
    return [frame async for frame in service.run_tts(text, context_id)]


@pytest.mark.asyncio
async def test_switches_language_and_persona_once_per_reply():
    service = _service()
    ws = service._websocket

    await _speak(service, "નમસ્તે, હું આરિયા છું.", "ctx-1")
    assert ws.sent[0]["type"] == "config"
    assert ws.sent[0]["data"]["target_language_code"] == "gu-IN"
    assert ws.sent[0]["data"]["speaker"] == "pooja_gu_customer"
    assert ws.sent[1] == {"type": "text", "data": {"text": "નમસ્તે, હું આરિયા છું."}}

    # Same reply, other script: no switch inside a reply.
    await _speak(service, "मैं मदद करूँगी।", "ctx-1")
    assert [m["type"] for m in ws.sent[2:]] == ["text"]

    # Next reply in Hindi switches back to the agent's own voice.
    await _speak(service, "मैं मदद करूँगी।", "ctx-2")
    assert ws.sent[3]["type"] == "config"
    assert ws.sent[3]["data"]["target_language_code"] == "hi-IN"
    assert ws.sent[3]["data"]["speaker"] == "aarti_hi_customer"


@pytest.mark.asyncio
async def test_english_and_same_language_send_no_config():
    service = _service()
    ws = service._websocket
    await _speak(service, "Hello, this is Aria.", "ctx-1")
    await _speak(service, "नमस्ते, मैं आरिया हूँ।", "ctx-2")
    assert [m["type"] for m in ws.sent] == ["text", "text"]


@pytest.mark.asyncio
async def test_v3_keeps_its_voice_when_switching():
    service = _service(voice="priya", model="bulbul:v3")
    ws = service._websocket
    await _speak(service, "வணக்கம்!", "ctx-1")
    assert ws.sent[0]["data"]["target_language_code"] == "ta-IN"
    assert ws.sent[0]["data"]["speaker"] == "priya"
