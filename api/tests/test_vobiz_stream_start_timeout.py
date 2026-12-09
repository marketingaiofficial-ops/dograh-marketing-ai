import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from api.db import db_client
from api.services.telephony.providers.vobiz.provider import (
    VobizProvider,
    _stream_start_timeout_seconds,
)


def _provider():
    return VobizProvider(
        {"auth_id": "MA123", "auth_token": "tok", "from_numbers": ["911234567890"]}
    )


class _SilentSocket:
    def __init__(self):
        self.closed = None

    async def receive_text(self):
        await asyncio.sleep(3600)

    async def close(self, code=1000, reason=""):
        self.closed = (code, reason)


@pytest.mark.parametrize(
    "raw,expected", [("", 0.0), ("x", 0.0), ("0", 0.0), ("-1", 0.0), ("10", 10.0)]
)
def test_timeout_setting(monkeypatch, raw, expected):
    monkeypatch.setenv("VOBIZ_STREAM_START_TIMEOUT_SECONDS", raw)
    assert _stream_start_timeout_seconds() == expected


@pytest.mark.asyncio
async def test_default_waits_without_limit(monkeypatch):
    monkeypatch.delenv("VOBIZ_STREAM_START_TIMEOUT_SECONDS", raising=False)
    ws = _SilentSocket()
    task = asyncio.create_task(_provider().handle_websocket(ws, 1, 2, 3))
    await asyncio.sleep(0.2)
    assert not task.done()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert ws.closed is None


def _session_mock(status=204):
    response = MagicMock()
    response.status = status
    response.text = AsyncMock(return_value="")
    resp_cm = MagicMock()
    resp_cm.__aenter__ = AsyncMock(return_value=response)
    resp_cm.__aexit__ = AsyncMock(return_value=False)
    session = MagicMock()
    session.delete = MagicMock(return_value=resp_cm)
    session_cm = MagicMock()
    session_cm.__aenter__ = AsyncMock(return_value=session)
    session_cm.__aexit__ = AsyncMock(return_value=False)
    return session_cm, session


@pytest.mark.asyncio
async def test_timeout_hangs_up_by_call_id_and_fails_run(monkeypatch):
    monkeypatch.setenv("VOBIZ_STREAM_START_TIMEOUT_SECONDS", "0.1")
    ws = _SilentSocket()
    session_cm, session = _session_mock()
    run = SimpleNamespace(gathered_context={"call_id": "abc-123"})
    with (
        patch.object(db_client, "get_workflow_run", new=AsyncMock(return_value=run)),
        patch(
            "api.services.workflow_run_failure.mark_workflow_run_failed",
            new=AsyncMock(),
        ) as failed,
        patch(
            "api.services.telephony.providers.vobiz.provider.aiohttp.ClientSession",
            return_value=session_cm,
        ),
    ):
        await asyncio.wait_for(_provider().handle_websocket(ws, 1, 2, 3), 2)
    url = session.delete.call_args.args[0]
    assert url.endswith("/v1/Account/MA123/Call/abc-123/")
    failed.assert_awaited_once()
    assert ws.closed[0] == 4408


@pytest.mark.asyncio
async def test_timeout_never_hangs_up_without_call_id(monkeypatch):
    monkeypatch.setenv("VOBIZ_STREAM_START_TIMEOUT_SECONDS", "0.1")
    ws = _SilentSocket()
    session_cm, session = _session_mock()
    run = SimpleNamespace(gathered_context={})
    with (
        patch.object(db_client, "get_workflow_run", new=AsyncMock(return_value=run)),
        patch(
            "api.services.workflow_run_failure.mark_workflow_run_failed",
            new=AsyncMock(),
        ),
        patch(
            "api.services.telephony.providers.vobiz.provider.aiohttp.ClientSession",
            return_value=session_cm,
        ),
    ):
        await asyncio.wait_for(_provider().handle_websocket(ws, 1, 2, 3), 2)
    session.delete.assert_not_called()
    assert ws.closed[0] == 4408
