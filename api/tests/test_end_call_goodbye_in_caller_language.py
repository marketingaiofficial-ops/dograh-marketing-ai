"""End Call tools can speak a goodbye the model writes in the caller's language."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from api.schemas.tool import EndCallConfig
from api.services.pipecat.speech_playback import PlaybackOutcome
from api.services.workflow.pipecat_engine_custom_tools import CustomToolManager
from api.services.workflow.tools.custom_tool import tool_to_function_schema


def _tool(goodbye_flag: bool | None, message: str = "Thank you, bye!"):
    config = {"endCallReason": False}
    if goodbye_flag is not None:
        config["goodbyeInCallerLanguage"] = goodbye_flag
    return SimpleNamespace(
        tool_uuid="end-call-uuid",
        name="End Call",
        description="End the call",
        category="end_call",
        definition={
            "schema_version": 1,
            "type": "end_call",
            "messages": [{"event": "start", "type": "text", "text": message}]
            if message
            else [],
            "config": config,
        },
    )


def test_config_defaults_off_and_accepts_flag():
    assert EndCallConfig().goodbyeInCallerLanguage is False
    assert EndCallConfig(goodbyeInCallerLanguage=True).goodbyeInCallerLanguage


@pytest.mark.parametrize("flag", [None, False])
def test_schema_unchanged_without_flag(flag):
    params = tool_to_function_schema(_tool(flag))["function"]["parameters"]
    assert "goodbye" not in params["properties"]
    assert params["required"] == []


def test_schema_asks_for_goodbye_with_flag():
    params = tool_to_function_schema(_tool(True))["function"]["parameters"]
    assert params["properties"]["goodbye"]["type"] == "string"
    assert "goodbye" in params["required"]


def _manager():
    speech = SimpleNamespace(outcome=PlaybackOutcome.PLAYED, wait=AsyncMock())
    engine = MagicMock()
    engine.queue_speech = AsyncMock(return_value=speech)
    engine.end_call_with_reason = AsyncMock()
    engine._gathered_context = {}
    return CustomToolManager(engine, agent=MagicMock()), engine


async def _call(tool, arguments):
    manager, engine = _manager()
    handler = manager._create_end_call_handler(tool, "end_call")
    params = SimpleNamespace(arguments=arguments, result_callback=AsyncMock())
    await handler(params)
    return engine


@pytest.mark.asyncio
async def test_speaks_models_goodbye_when_enabled():
    engine = await _call(_tool(True), {"goodbye": " આભાર, તમારો દિવસ શુભ રહે! "})
    engine.queue_speech.assert_awaited_once_with(text="આભાર, તમારો દિવસ શુભ રહે!")
    engine.end_call_with_reason.assert_awaited_once()
    assert engine.end_call_with_reason.call_args.kwargs["abort_immediately"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [{}, {"goodbye": "   "}, {"goodbye": 3}])
async def test_falls_back_to_fixed_message_when_model_sends_none(arguments):
    engine = await _call(_tool(True), arguments)
    engine.queue_speech.assert_awaited_once()
    assert engine.queue_speech.call_args.kwargs["text"] == "Thank you, bye!"


@pytest.mark.asyncio
async def test_flag_off_ignores_goodbye_argument():
    engine = await _call(_tool(False), {"goodbye": "Bye in Gujarati"})
    assert engine.queue_speech.call_args.kwargs["text"] == "Thank you, bye!"


@pytest.mark.asyncio
async def test_flag_on_without_fixed_message_and_no_goodbye_ends_immediately():
    engine = await _call(_tool(True, message=""), {})
    engine.queue_speech.assert_not_awaited()
    assert engine.end_call_with_reason.call_args.kwargs["abort_immediately"] is True
