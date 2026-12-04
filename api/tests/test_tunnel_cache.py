"""The cloudflared lookup is cached and the health check never waits on it."""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from api.routes.main import health
from api.utils.tunnel import TunnelURLProvider


@pytest.fixture(autouse=True)
def _clear_tunnel_cache():
    TunnelURLProvider.clear_cache()
    yield
    TunnelURLProvider.clear_cache()


@pytest.mark.asyncio
async def test_tunnel_lookup_is_cached_including_failures():
    with patch.object(
        TunnelURLProvider, "_get_cloudflared_urls", new=AsyncMock(return_value=None)
    ) as lookup:
        for _ in range(3):
            with pytest.raises(ValueError):
                await TunnelURLProvider.get_tunnel_urls()
    assert lookup.await_count == 1


@pytest.mark.asyncio
async def test_tunnel_lookup_returns_cached_urls():
    urls = ("https://abc.trycloudflare.com", "wss://abc.trycloudflare.com")
    with patch.object(
        TunnelURLProvider, "_get_cloudflared_urls", new=AsyncMock(return_value=urls)
    ) as lookup:
        assert await TunnelURLProvider.get_tunnel_urls() == urls
        assert await TunnelURLProvider.get_tunnel_urls() == urls
    assert lookup.await_count == 1


@pytest.mark.asyncio
async def test_health_does_not_wait_for_slow_cloudflared():
    async def slow_lookup():
        await asyncio.sleep(5)
        return None

    with (
        patch("api.constants.BACKEND_API_ENDPOINT", "http://localhost:8000"),
        patch.object(TunnelURLProvider, "_get_cloudflared_urls", new=slow_lookup),
    ):
        response = await asyncio.wait_for(health(), timeout=0.5)
        assert response.tunnel_url is None
        TunnelURLProvider._refresh_task.cancel()


@pytest.mark.asyncio
async def test_health_reports_cached_tunnel_url():
    urls = ("https://abc.trycloudflare.com", "wss://abc.trycloudflare.com")
    with (
        patch("api.constants.BACKEND_API_ENDPOINT", "http://localhost:8000"),
        patch.object(
            TunnelURLProvider, "_get_cloudflared_urls", new=AsyncMock(return_value=urls)
        ),
    ):
        await TunnelURLProvider.get_tunnel_urls()
        response = await health()
    assert response.tunnel_url == "https://abc.trycloudflare.com"
