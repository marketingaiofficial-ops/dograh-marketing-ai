"""Records who did what in a workspace (fork, add-only).

Three entry points, none of them inside Dograh's own code paths:

* ``AuditLogMiddleware`` watches the dashboard's and the API's changing
  requests (``audit_rules.RULES``);
* ``AuditMcpMiddleware`` watches the tools AI assistants and the AI builder use;
* ``audited_builder_run`` watches the AI builder's own saves in the worker.

Each looks at the item before the change and again after it worked, and stores
the difference. A problem in here is logged and swallowed: it can never fail,
or change the reply of, the request it is watching.
"""

from __future__ import annotations

import asyncio
import functools
import json
from dataclasses import dataclass
from typing import Any

from fastmcp.server.middleware import Middleware
from loguru import logger

from api.db.yvos_audit_client import Snapshot, yvos_audit_db
from api.services.yvos import audit_rules as rules
from api.services.yvos.audit_diff import changes, text
from api.services.yvos.auth_limits import client_address
from api.services.yvos.config import _bool

# A slow database must not hold up the request being watched.
_TIMEOUT_SECONDS = 3.0
_MAX_REQUEST = 256 * 1024
_MAX_RESPONSE = 8 * 1024 * 1024


@dataclass(frozen=True)
class Actor:
    user_id: int | None
    email: str | None
    organization_id: int | None
    source: str
    api_key_prefix: str | None = None


def enabled() -> bool:
    return _bool("YVOS_AUDIT_LOG", True)


async def _quietly(awaitable, what: str) -> Any:
    try:
        return await asyncio.wait_for(awaitable, _TIMEOUT_SECONDS)
    except Exception as exc:  # noqa: BLE001 - never affects the request
        logger.error("[yvos audit] could not {}: {!r}", what, exc)
        return None


def _dig(value: Any, path: str) -> Any:
    """``_dig(reply, "user.organization_id")``; a list gives every item's value."""
    for name in path.split("."):
        if isinstance(value, list):
            value = [v.get(name) for v in value if isinstance(v, dict)]
        elif isinstance(value, dict):
            value = value.get(name)
        else:
            return None
    return value


# ---------------------------------------------------------------------- #
# Who
# ---------------------------------------------------------------------- #
async def _signed_in(headers: dict[str, str]) -> Actor | None:
    """The caller, resolved by Dograh's own sign-in check."""
    from fastapi import HTTPException

    from api.services.auth.depends import get_user

    authorization, api_key = headers.get("authorization"), headers.get("x-api-key")
    if not authorization and not api_key:
        return None
    try:
        user = await get_user(authorization, api_key)
    except HTTPException:
        return None  # Dograh refuses the request too, so there is nothing to log.
    source = "api_key" if api_key else "dashboard"
    if not api_key and _is_login_as(authorization):
        source = "support_login"
    return Actor(
        user.id,
        user.email,
        user.selected_organization_id,
        source,
        api_key[:8] if api_key else None,
    )


def _is_login_as(authorization: str | None) -> bool:
    """Whether this session was opened by a platform admin ("Log in as")."""
    from api.constants import AUTH_PROVIDER
    from api.utils.auth import decode_jwt_token

    if AUTH_PROVIDER != "local" or not authorization:
        return False
    try:
        token = authorization.split(" ", 1)[-1].strip()
        return bool(decode_jwt_token(token).get("yvos_login_as_by"))
    except Exception:  # noqa: BLE001 - an ordinary or unreadable session
        return False


# ---------------------------------------------------------------------- #
# Writing an entry
# ---------------------------------------------------------------------- #
async def _write(
    actor: Actor,
    organization_id: int,
    module: str,
    action: str,
    *,
    kind: str | None = None,
    item_id: Any = None,
    before: Snapshot | None = None,
    extra: list[dict] | None = None,
    name: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    after = (
        await yvos_audit_db.snapshot(kind, organization_id, item_id)
        if kind and item_id is not None
        else None
    )
    found = [
        *(extra or []),
        *changes(before.data if before else None, after.data if after else None),
    ]
    if action == "updated" and kind and not found:
        return  # Saved without changing anything.
    shown = after or before
    item = shown.id if shown else item_id
    await yvos_audit_db.add(
        organization_id=organization_id,
        module=module,
        action=action,
        resource_id=str(item)[:64] if item is not None else None,
        resource_name=((shown.name if shown else None) or name or "")[:300] or None,
        user_id=actor.user_id,
        user_email=actor.email,
        source=actor.source,
        api_key_prefix=actor.api_key_prefix,
        ip_address=ip_address,
        user_agent=(user_agent or "")[:300] or None,
        changes=found,
        meta={},
    )


async def record_platform_export(user, what: str, rows: int) -> None:
    """A platform admin downloaded a list; shown in their own workspace's log."""
    if not enabled() or not user.selected_organization_id:
        return
    await _quietly(
        _write(
            Actor(user.id, user.email, None, "platform_admin"),
            user.selected_organization_id,
            "platform",
            "exported",
            name=f"{what} ({rows} rows)",
        ),
        "log an export",
    )


async def record_export(user, organization_id: int, filters: dict, rows: int) -> None:
    """A download of the audit log itself, listed under Exports."""
    await yvos_audit_db.add(
        organization_id=organization_id,
        module="audit_logs",
        action="exported",
        user_id=user.id,
        user_email=user.email,
        source="dashboard",
        changes=[],
        meta={"filters": filters, "rows": rows},
    )


# ---------------------------------------------------------------------- #
# Dashboard and API requests
# ---------------------------------------------------------------------- #
class AuditLogMiddleware:
    def __init__(self, app, api_prefix: str = "/api/v1"):
        self.app = app
        self._prefix = api_prefix

    async def __call__(self, scope, receive, send):
        if (
            scope.get("type") != "http"
            or scope.get("method") in ("GET", "HEAD", "OPTIONS")
            or not (path := scope.get("path") or "").startswith(self._prefix)
            or (match := rules.find(scope["method"], path[len(self._prefix) :])) is None
            or not enabled()
        ):
            return await self.app(scope, receive, send)
        watch = _Watch(scope, *match)
        await _quietly(watch.start(), f"read the item before {path}")
        await self.app(scope, watch.receive(receive), watch.send(send))


class _Watch:
    """One request being watched, from arrival to the end of its reply."""

    def __init__(self, scope, rule: rules.Rule, params: dict[str, str]):
        self.rule, self.params, self.scope = rule, params, scope
        self.headers = {
            k.decode("latin-1").lower(): v.decode("latin-1")
            for k, v in scope.get("headers") or []
        }
        self.actor: Actor | None = None
        self.before: Snapshot | None = None
        self.item_id: Any = None
        self._request, self._reply = bytearray(), bytearray()
        self._worked = False

    async def start(self) -> None:
        rule = self.rule
        if rule.person_from_response:
            return
        self.actor = await _signed_in(self.headers)
        if self.actor is None:
            return
        if rule.id_from == rules.PATH:
            self.item_id = self.params[rule.id_name or list(self.params)[-1]]
        elif rule.id_from == rules.ACTOR:
            self.item_id = self.actor.user_id
        elif rule.id_from == rules.ORG and not rule.org_from:
            self.item_id = self.actor.organization_id
        elif rule.id_from == rules.ORG and rule.org_from == "customer":
            self.item_id = self.params["organization_id"]
        elif rule.id_from == rules.SESSION and self.actor.organization_id:
            self.item_id = await yvos_audit_db.conversation_agent(
                self.actor.organization_id, self.params["session_id"]
            )
        organization_id = self._organization_id(None)
        if rule.kind and organization_id and self.item_id is not None:
            self.before = await yvos_audit_db.snapshot(
                rule.kind, organization_id, self.item_id
            )

    def _organization_id(self, reply: Any) -> int | None:
        if self.rule.org_from == "customer":
            return int(self.params["organization_id"])
        if self.rule.org_from:
            return _dig(reply, self.rule.org_from)
        return self.actor.organization_id if self.actor else None

    def receive(self, receive):
        if not self.rule.body:
            return receive

        async def watched():
            message = await receive()
            if len(self._request) < _MAX_REQUEST:
                self._request += message.get("body", b"")
            return message

        return watched

    def send(self, send):
        async def watched(message):
            if message["type"] == "http.response.start":
                self._worked = 200 <= message["status"] < 300
            elif message["type"] == "http.response.body" and self._worked:
                if len(self._reply) <= _MAX_RESPONSE:
                    self._reply += message.get("body", b"")
                if not message.get("more_body", False):
                    # Before the last bytes go out, so the entry is there by
                    # the time the person sees their change.
                    self._worked = False
                    await _quietly(self.finish(), f"log {self.scope.get('path')}")
            await send(message)

        return watched

    async def finish(self) -> None:
        rule, reply = self.rule, _json(self._reply)
        if rule.person_from_response:
            user = _dig(reply, "user") or {}
            self.actor = Actor(user.get("id"), user.get("email"), None, "dashboard")
        actor = self.actor
        if actor is None:
            return
        organization_id = self._organization_id(reply)
        if not organization_id:
            return
        action, items, name = rule.action, [self.item_id], None
        if rule.id_from == rules.ACTOR:
            items, name = [actor.user_id], actor.email
        elif rule.id_from == rules.ORG:
            items = [organization_id]
        elif rule.id_from == rules.RESPONSE:
            found = _dig(reply, rule.id_name or "id")
            items = found if isinstance(found, list) else [found]
        elif rule.id_from == rules.SESSION:
            items = [_dig(reply, rule.id_name) or self.item_id]
            action = "updated" if self.before else "created"
        source = actor.source
        if rule.path.startswith("/yvos/admin/"):
            source = "platform_admin"
        elif rule.id_from == rules.SESSION:
            source = "ai_builder"
        if rule.path.endswith("/login-as"):
            name = _dig(reply, "user.email")
        elif rule.body and not rule.kind:
            name = _dig(_json(self._request), "name")
        for item_id in items:
            await _write(
                Actor(
                    actor.user_id,
                    actor.email,
                    organization_id,
                    source,
                    actor.api_key_prefix,
                ),
                int(organization_id),
                rule.module,
                action,
                kind=rule.kind,
                item_id=item_id,
                before=self.before,
                extra=self._typed_in(),
                name=name if isinstance(name, str) else None,
                ip_address=client_address(self.scope),
                user_agent=self.headers.get("user-agent"),
            )

    def _typed_in(self) -> list[dict]:
        """The request fields a rule asks for, such as a version's name."""
        sent = _json(self._request) if self.rule.body else None
        if not isinstance(sent, dict):
            return []
        return [
            {
                "field": name.replace("_", " ").capitalize(),
                "before": None,
                "after": text(sent[name]),
                "secret": False,
            }
            for name in self.rule.body
            if text(sent.get(name)) is not None
        ]


def _json(raw: bytes | bytearray) -> Any:
    try:
        return json.loads(raw)
    except ValueError:
        return None


# ---------------------------------------------------------------------- #
# AI assistants (MCP) and the AI builder
# ---------------------------------------------------------------------- #
class AuditMcpMiddleware(Middleware):
    async def on_call_tool(self, context, call_next):
        rule = rules.MCP_RULES.get(context.message.name)
        if rule is None or not enabled():
            return await call_next(context)
        module, action, kind, argument, reply_id, worked = rule
        arguments = context.message.arguments or {}
        actor, before = None, None
        item_id = arguments.get(argument) if argument else None

        async def start():
            nonlocal actor, before
            actor = await _mcp_actor()
            if actor and actor.organization_id and item_id is not None:
                before = await yvos_audit_db.snapshot(
                    kind, actor.organization_id, item_id
                )

        await _quietly(start(), f"read the item before {context.message.name}")
        result = await call_next(context)
        reply = result.structured_content or {}
        if (
            actor
            and actor.organization_id
            and not getattr(result, "is_error", False)
            and (worked is None or reply.get(worked) is True)
        ):
            await _quietly(
                _write(
                    actor,
                    actor.organization_id,
                    module,
                    action,
                    kind=kind,
                    item_id=reply.get(reply_id) if reply_id else item_id,
                    before=before,
                ),
                f"log {context.message.name}",
            )
        return result


async def _mcp_actor() -> Actor | None:
    from fastapi import HTTPException

    from api.mcp_server.auth import authenticate_mcp_request, builder_mcp_user

    try:
        user = await authenticate_mcp_request()
    except HTTPException:
        return None
    source = "ai_builder" if builder_mcp_user.get() is not None else "mcp"
    return Actor(user.id, user.email, user.selected_organization_id, source)


def install_mcp_audit() -> None:
    """Watch the MCP tools. Safe to call more than once."""
    from api.mcp_server import mcp

    if not any(isinstance(m, AuditMcpMiddleware) for m in mcp.middleware):
        mcp.add_middleware(AuditMcpMiddleware())


def audited_builder_run(task):
    """Wrap the worker's AI builder job so edits it saves are logged."""

    @functools.wraps(task)
    async def run(ctx, run_id: str):
        if not enabled():
            return await task(ctx, run_id)
        actor, workflow_id, before = None, None, None

        async def start():
            nonlocal actor, workflow_id, before
            from api.db import db_client

            install_mcp_audit()
            found = await yvos_audit_db.builder_run(run_id)
            if found is None or found[2] is None:
                return
            organization_id, user_id, workflow_id = found
            before = await yvos_audit_db.snapshot("agent", organization_id, workflow_id)
            user = await db_client.get_user_by_id(user_id)
            actor = Actor(
                user_id, user.email if user else None, organization_id, "ai_builder"
            )

        await _quietly(start(), "read the agent before the AI builder ran")
        try:
            return await task(ctx, run_id)
        finally:
            if actor and before:
                await _quietly(
                    _write(
                        actor,
                        actor.organization_id,
                        "agents",
                        "updated",
                        kind="agent",
                        item_id=workflow_id,
                        before=before,
                    ),
                    "log the AI builder's edit",
                )

    return run
