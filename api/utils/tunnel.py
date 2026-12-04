"""Utility for getting the cloudflared tunnel URL at runtime."""

import asyncio
import re
import time
from typing import Optional

import aiohttp
from loguru import logger

# How long a lookup result is reused. Without a cache every webhook URL build
# and every /health call queried cloudflared, and on installs where the
# "cloudflared" host doesn't resolve each query took seconds, which tripped the
# UI's 3 s health check ("Backend connection failed"). Kept short because quick
# tunnels get a new hostname whenever cloudflared restarts.
_CACHE_TTL_SECONDS = 30.0
_METRICS_TIMEOUT_SECONDS = 2.0


class TunnelURLProvider:
    """Provider for getting tunnel URLs from cloudflared service."""

    _cached_urls: Optional[tuple[str, str]] = None
    _cached_at: float | None = None
    _lock: asyncio.Lock | None = None
    _refresh_task: asyncio.Task | None = None

    @classmethod
    def _cache_fresh(cls) -> bool:
        return (
            cls._cached_at is not None
            and time.monotonic() - cls._cached_at < _CACHE_TTL_SECONDS
        )

    @classmethod
    async def _lookup(cls) -> Optional[tuple[str, str]]:
        """Return tunnel URLs, querying cloudflared at most once per TTL."""
        if cls._cache_fresh():
            return cls._cached_urls
        if cls._lock is None:
            cls._lock = asyncio.Lock()
        async with cls._lock:
            if cls._cache_fresh():
                return cls._cached_urls
            try:
                urls = await cls._get_cloudflared_urls()
            except Exception as e:
                logger.warning(f"Failed to get tunnel URL from cloudflared: {e}")
                urls = None
            cls._cached_urls = urls
            cls._cached_at = time.monotonic()
            return urls

    @classmethod
    def cached_tunnel_urls(cls) -> Optional[tuple[str, str]]:
        """Last known tunnel URLs without doing any I/O.

        For latency-sensitive callers such as the health check. When the cached
        value is stale (or missing) a refresh is started in the background, so
        the next call sees the current tunnel.
        """
        if not cls._cache_fresh() and (
            cls._refresh_task is None or cls._refresh_task.done()
        ):
            try:
                cls._refresh_task = asyncio.get_running_loop().create_task(
                    cls._lookup()
                )
            except RuntimeError:
                pass  # no running loop; nothing to schedule
        return cls._cached_urls

    @classmethod
    def clear_cache(cls) -> None:
        cls._cached_urls = None
        cls._cached_at = None

    @classmethod
    async def get_tunnel_urls(cls) -> tuple[str, str]:
        """
        Get the tunnel URLs for external access.

        Returns:
            tuple[str, str]: (https_url, wss_url) - Both URLs include full protocol

        Raises:
            ValueError: If no tunnel URL can be determined
        """
        urls = await cls._lookup()
        if urls:
            return urls

        raise ValueError(
            "No tunnel URL available. Please set BACKEND_API_ENDPOINT environment "
            "variable or ensure cloudflared service is running."
        )

    @classmethod
    async def _get_cloudflared_urls(cls) -> Optional[tuple[str, str]]:
        """
        Query cloudflared metrics endpoint to get the tunnel URLs.

        Returns:
            Optional[tuple[str, str]]: (https_url, wss_url) with full protocols, or None if not found
        """
        try:
            # Try to connect to cloudflared metrics endpoint
            # The service name in docker-compose is 'cloudflared'
            metrics_url = "http://cloudflared:2000/metrics"

            async with aiohttp.ClientSession() as session:
                async with session.get(
                    metrics_url,
                    timeout=aiohttp.ClientTimeout(total=_METRICS_TIMEOUT_SECONDS),
                ) as response:
                    if response.status != 200:
                        logger.warning(
                            f"Cloudflared metrics returned status {response.status}"
                        )
                        return None

                    text = await response.text()

                    # Look for the tunnel URL in metrics
                    # Cloudflared exposes this in the userHostname metric
                    match = re.search(r'userHostname="([^"]+)"', text)
                    if match:
                        hostname = match.group(1)
                        # Remove https:// or wss:// if present
                        hostname = hostname.replace("https://", "").replace(
                            "wss://", ""
                        )
                        return "https://" + hostname, "wss://" + hostname

                    # Alternative: Look for trycloudflare.com domain
                    match = re.search(r"([a-z0-9-]+\.trycloudflare\.com)", text)
                    if match:
                        hostname = match.group(1)
                        hostname = hostname.replace("https://", "").replace(
                            "wss://", ""
                        )
                        return f"https://{hostname}", f"wss://{hostname}"

                    logger.warning("Could not find tunnel URL in cloudflared metrics")
                    return None

        except asyncio.TimeoutError:
            logger.warning("Timeout connecting to cloudflared metrics endpoint")
            return None
        except aiohttp.ClientError as e:
            logger.warning(f"Error connecting to cloudflared: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error getting cloudflared URL: {e}")
            return None
