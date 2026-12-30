"""A silent Vobiz stream is re-opened on the same call, once, when enabled."""

import asyncio
import json
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from starlette.websockets import WebSocketDisconnect

from api.db import db_client
from api.services.telephony.providers.vobiz import provider as vobiz
from api.services.telephony.providers.vobiz.provider import (
    STREAM_RESTARTS_KEY,
    VobizProvider,
    _stream_restart_after_seconds,
)

START = json.dumps(
    {"event": "start", "start": {"streamId": "stream-1", "callId": "abc-123"}}
)


def _provider():
    return VobizProvider(
        {"auth_id": "MA123", "auth_token": "tok", "from_numbers": ["911234567890"]}
    )


class _Socket:
    """Sends `message` (or raises it) after `delay`; silent when delay is None."""

    def __init__(self, message=START, delay=None):
        self.message, self.delay, self.closed = message, delay, None

    async def receive_text(self):
        await asyncio.sleep(3600 if self.delay is None else self.delay)
        if isinstance(self.message, Exception):
            raise self.message
        return self.message

    async def close(self, code=1000, reason=""):
        self.closed = (code, reason)


def _response(status):
    response = MagicMock(status=status, text=AsyncMock(return_value="body"))
    return MagicMock(
        __aenter__=AsyncMock(return_value=response),
        __aexit__=AsyncMock(return_value=False),
    )


@contextmanager
def _world(monkeypatch, *, context=None, status=202, state="initialized", post=None):
    """Fake DB, Vobiz API and pipeline; timings shrunk to fractions of a second."""
    monkeypatch.setenv("VOBIZ_STREAM_RESTART_AFTER_SECONDS", "0.05")
    monkeypatch.setenv("VOBIZ_STREAM_START_TIMEOUT_SECONDS", "0.3")
    monkeypatch.setattr(vobiz, "_OLD_STREAM_CLOSE_WAIT_SECONDS", 0.1)
    run = SimpleNamespace(
        gathered_context={"call_id": "abc-123"} if context is None else context,
        state=state,
    )

    async def update(run_id, gathered_context=None, **_):
        run.gathered_context = {**run.gathered_context, **(gathered_context or {})}

    session = MagicMock()
    session.post = post or MagicMock(return_value=_response(status))
    session.delete = MagicMock(return_value=_response(204))
    session_cm = MagicMock(
        __aenter__=AsyncMock(return_value=session),
        __aexit__=AsyncMock(return_value=False),
    )
    with (
        patch.object(db_client, "get_workflow_run", new=AsyncMock(return_value=run)),
        patch.object(
            db_client, "update_workflow_run", new=AsyncMock(side_effect=update)
        ),
        patch(
            "api.services.workflow_run_failure.mark_workflow_run_failed",
            new=AsyncMock(),
        ) as failed,
        patch(
            "api.services.pipecat.run_pipeline.run_pipeline_telephony", new=AsyncMock()
        ) as pipeline,
        patch.object(
            vobiz,
            "get_backend_endpoints",
            new=AsyncMock(return_value=("https://x.test", "wss://x.test")),
        ),
        patch.object(vobiz.aiohttp, "ClientSession", return_value=session_cm),
    ):
        yield SimpleNamespace(
            run=run, session=session, failed=failed, pipeline=pipeline
        )


async def _handle(ws):
    await asyncio.wait_for(_provider().handle_websocket(ws, 1, 2, 3), 3)


@pytest.mark.parametrize(
    "raw,expected", [("", 0.0), ("x", 0.0), ("-1", 0.0), ("3", 3.0)]
)
def test_setting_is_off_unless_positive(monkeypatch, raw, expected):
    monkeypatch.setenv("VOBIZ_STREAM_RESTART_AFTER_SECONDS", raw)
    assert _stream_restart_after_seconds() == expected


@pytest.mark.asyncio
async def test_normal_start_is_untouched(monkeypatch):
    with _world(monkeypatch) as w:
        await _handle(_Socket(delay=0))
    w.pipeline.assert_awaited_once()
    w.session.post.assert_not_called()
    w.session.delete.assert_not_called()


@pytest.mark.asyncio
async def test_silent_stream_is_restarted_and_second_stream_serves_the_call(
    monkeypatch,
):
    first, second = _Socket(), _Socket(delay=0)
    with _world(monkeypatch) as w:
        await _handle(first)
        w.pipeline.assert_not_awaited()
        await _handle(second)
    call = w.session.post.call_args
    assert call.args[0].endswith("/v1/Account/MA123/Call/abc-123/")
    assert call.kwargs["json"] == {
        "legs": "aleg",
        "aleg_url": "https://x.test/api/v1/telephony/vobiz-xml"
        "?workflow_id=1&workflow_run_id=3&organization_id=2",
        "aleg_method": "POST",
    }
    assert first.closed[0] == 4408
    w.pipeline.assert_awaited_once()
    w.session.delete.assert_not_called()
    w.failed.assert_not_awaited()


@pytest.mark.asyncio
async def test_second_silent_stream_ends_the_call_without_a_loop(monkeypatch):
    with _world(monkeypatch) as w:
        await _handle(_Socket())
        await _handle(_Socket())
    assert w.session.post.call_count == 1
    assert w.run.gathered_context[STREAM_RESTARTS_KEY] == 1
    w.session.delete.assert_called_once()
    w.failed.assert_awaited_once()


@pytest.mark.asyncio
async def test_refused_restart_falls_back_to_hangup(monkeypatch):
    with _world(monkeypatch, status=500) as w:
        await _handle(_Socket())
    w.session.delete.assert_called_once()
    w.failed.assert_awaited_once()


@pytest.mark.asyncio
async def test_late_start_after_refused_restart_still_serves_the_call(monkeypatch):
    with _world(monkeypatch, status=500) as w:
        await _handle(_Socket(delay=0.15))
    w.pipeline.assert_awaited_once()
    w.session.delete.assert_not_called()


@pytest.mark.asyncio
async def test_lost_reply_never_hangs_up_a_call_the_new_stream_serves(monkeypatch):
    post = MagicMock(side_effect=TimeoutError())
    ws = _Socket()
    with _world(monkeypatch, post=post, state="running") as w:
        await _handle(ws)
    w.session.delete.assert_not_called()
    w.failed.assert_not_awaited()
    assert ws.closed[0] == 4408


@pytest.mark.asyncio
async def test_no_call_id_means_no_restart(monkeypatch):
    with _world(monkeypatch, context={}) as w:
        await _handle(_Socket())
    w.session.post.assert_not_called()
    w.session.delete.assert_not_called()


@pytest.mark.asyncio
async def test_caller_hanging_up_while_waiting_is_a_plain_disconnect(monkeypatch):
    with _world(monkeypatch) as w, pytest.raises(WebSocketDisconnect):
        await _handle(_Socket(WebSocketDisconnect(1000), delay=0))
    w.session.post.assert_not_called()
