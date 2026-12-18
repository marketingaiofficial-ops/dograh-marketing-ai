"""Lock platform-shared provider keys against the customer (fork, add-only).

Owner-approved hook (Dec 17): one ``add_middleware`` line in ``api/app.py``.

A customer workspace may *use* a connection the platform shared with it, but
must not change it: a new base URL or endpoint would send the platform's key
to another server, and editing, archiving or restoring it would break the
setup the platform pays for. Only Dograh's three connection-changing routes
are blocked, and only for the shared copies; every other request, and every
connection the customer made themselves, passes through untouched.

A platform admin removes a shared key from Admin, Customers instead, and the
billing sweep copies key rotations over directly in the database.
"""

from __future__ import annotations

import json
import re
import time

from loguru import logger

_CACHE_SECONDS = 10.0
_cache: dict[str, object] = {"at": 0.0, "uuids": frozenset()}

BLOCKED_MESSAGE = (
    "This key is provided by the platform and is managed for you. "
    "Add your own connection if you want to use your own key."
)


def forget() -> None:
    """Drop the cached list (after sharing or removing a key)."""
    _cache["at"] = 0.0


async def _shared_uuids() -> frozenset:
    now = time.monotonic()
    if now - float(_cache["at"]) < _CACHE_SECONDS:
        return _cache["uuids"]  # type: ignore[return-value]
    from api.db.yvos_client import yvos_db

    uuids = frozenset(await yvos_db.platform_connection_uuids())
    _cache.update(at=now, uuids=uuids)
    return uuids


class PlatformKeyGuardMiddleware:
    def __init__(self, app, api_prefix: str = "/api/v1"):
        self.app = app
        base = re.escape(f"{api_prefix}/model-connections/provider-connections/")
        self._change = re.compile(rf"^{base}([^/]+)/?$")
        self._restore = re.compile(rf"^{base}([^/]+)/restore/?$")

    def _target(self, method: str, path: str) -> str | None:
        if method in ("PATCH", "PUT", "DELETE"):
            match = self._change.match(path)
        elif method == "POST":
            match = self._restore.match(path)
        else:
            return None
        return match.group(1) if match else None

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        uuid = self._target(scope.get("method", ""), scope.get("path", ""))
        if uuid is None:
            return await self.app(scope, receive, send)
        try:
            shared = uuid in await _shared_uuids()
        except Exception as exc:  # fail closed only for the guarded routes
            logger.error(f"[yvos keys] guard could not read shared keys: {exc}")
            shared = True
        if not shared:
            return await self.app(scope, receive, send)
        body = json.dumps({"detail": BLOCKED_MESSAGE}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
