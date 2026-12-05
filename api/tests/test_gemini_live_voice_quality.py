"""Gemini Live phone-quality behaviour: language hints and in-session node updates."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from google.genai.types import LiveConnectConfig
from pipecat.services.google.gemini_live.llm import GeminiLiveLLMService

from api.services.pipecat.realtime.gemini_live import (
    IN_SESSION_NODE_UPDATES_ENV,
    DograhGeminiLiveLLMService,
    transcription_language_codes,
)
from api.services.pipecat.realtime.gemini_live_vertex import (
    DograhGeminiLiveVertexLLMService,
)


class _Service(DograhGeminiLiveLLMService):
    def create_client(self):
        self._client = SimpleNamespace(
            aio=SimpleNamespace(live=SimpleNamespace(connect=None))
        )


class _Session:
    def __init__(self):
        self.send_context_update = AsyncMock()
        self.send_client_content = AsyncMock()
        self.send_tool_response = AsyncMock()
        self.send_realtime_input = AsyncMock()
        self.close = AsyncMock()


def _make(model: str, language: str | None = None) -> _Service:
    kwargs = {"model": model, "voice": "Aoede"}
    if language:
        kwargs["language"] = language
    service = _Service(api_key="k", settings=_Service.Settings(**kwargs))
    service.push_error = AsyncMock()
    service._settings.system_instruction = "new node prompt"
    return service


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("hi", ["hi", "en-IN"]),
        ("hi-IN", ["hi-IN", "en-IN"]),
        ("ta-IN", ["ta-IN", "en-IN"]),
        ("pa", ["pa", "en-IN"]),
        ("or", ["or", "en-IN"]),
        ("ur", ["ur", "en-IN"]),
        ("en-IN", ["en-IN"]),
        ("en", ["en"]),
        ("es", ["es", "en-US"]),
        (None, []),
        ("multi", []),
        ("auto", []),
    ],
)
def test_transcription_language_codes(language, expected):
    assert transcription_language_codes(language) == expected


@pytest.mark.asyncio
async def test_connection_pins_input_transcription_language(monkeypatch):
    seen = {}

    async def connect(self, config):
        seen["config"] = config

    monkeypatch.setattr(GeminiLiveLLMService, "_connection_task_handler", connect)
    service = _make("gemini-3.8-live", "hi")
    await service._connection_task_handler(LiveConnectConfig())

    assert seen["config"].input_audio_transcription.language_codes == [
        "hi",
        "en-IN",
    ]


@pytest.mark.parametrize(
    ("cls", "model", "env", "expected"),
    [
        (_Service, "gemini-3.8-live", None, True),
        (_Service, "gemini-3.8-live-extended-thinking", None, False),
        (_Service, "gemini-4-live", None, True),
        (_Service, "gemini-3.8-live", "on", True),
        (_Service, "gemini-4-live", "off", False),
        (DograhGeminiLiveVertexLLMService, "gemini-3.8-live", None, True),
        (
            DograhGeminiLiveVertexLLMService,
            "gemini-3.8-live-extended-thinking",
            None,
            False,
        ),
        (DograhGeminiLiveVertexLLMService, "gemini-live-2.5-flash", None, False),
    ],
)
def test_in_session_update_support(monkeypatch, cls, model, env, expected):
    if env is None:
        monkeypatch.delenv(IN_SESSION_NODE_UPDATES_ENV, raising=False)
    else:
        monkeypatch.setenv(IN_SESSION_NODE_UPDATES_ENV, env)
    service = object.__new__(cls)
    service._settings = SimpleNamespace(model=model)
    assert service._supports_in_session_context_update() is expected


@pytest.mark.asyncio
async def test_node_transition_updates_open_session_without_reconnect(monkeypatch):
    monkeypatch.setenv(IN_SESSION_NODE_UPDATES_ENV, "on")
    service = _make("gemini-3.8-live")
    session = _Session()
    service._session = session
    service._disconnect = AsyncMock()
    service._connect = AsyncMock()

    handled = await service._handle_changed_settings(
        {"system_instruction": "old prompt"}
    )

    assert handled == {"system_instruction"}
    session.send_context_update.assert_awaited_once()
    kwargs = session.send_context_update.await_args.kwargs
    assert kwargs["system_instruction"] == "new node prompt"
    assert kwargs["tools"] == []
    service._disconnect.assert_not_awaited()
    service._connect.assert_not_awaited()
    assert service._awaiting_node_transition_context is False


@pytest.mark.asyncio
async def test_failed_in_session_update_falls_back_to_reconnect(monkeypatch):
    monkeypatch.setenv(IN_SESSION_NODE_UPDATES_ENV, "on")
    service = _make("gemini-3.8-live")
    session = _Session()
    session.send_context_update.side_effect = RuntimeError("unsupported")
    service._session = session
    service._disconnect = AsyncMock()
    service._connect = AsyncMock()

    await service._handle_changed_settings({"system_instruction": "old prompt"})

    service._disconnect.assert_awaited_once_with(preserve_pending_end_frame=True)
    service._connect.assert_awaited_once_with(session_resumption_handle=None)
    assert service._awaiting_node_transition_context is True
