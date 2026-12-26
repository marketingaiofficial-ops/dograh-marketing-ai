"""YourVoiceOS audit log (fork, add-only)."""

from __future__ import annotations

import csv
import io
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient

from api.db.yvos_audit_client import yvos_audit_db
from api.services.yvos import audit, audit_rules
from api.services.yvos.audit_diff import changes
from api.utils.auth import create_jwt_token, hash_password

API = "/api/v1"
FLOW = {
    "nodes": [
        {
            "id": "1",
            "type": "startCall",
            "position": {"x": 0, "y": 0},
            "data": {"name": "Greeting", "prompt": "Say hello", "is_start": True},
        },
        {
            "id": "2",
            "type": "endCall",
            "position": {"x": 0, "y": 200},
            "data": {"name": "Goodbye", "prompt": "Say bye", "is_end": True},
        },
    ],
    "edges": [
        {
            "id": "1-2",
            "source": "1",
            "target": "2",
            "data": {"label": "End", "condition": "The caller is done"},
        }
    ],
}


async def _person(db_session, slug, *, role="owner", org=None, superuser=False):
    user = await db_session.create_user_with_email(
        email=f"{slug}@example.com", password_hash=hash_password("pass12345"), name=slug
    )
    if org is None:
        org, _ = await db_session.get_or_create_organization_by_provider_id(
            f"org_{slug}", user.id
        )
    await db_session.add_user_to_organization(user.id, org.id, role=role)
    await db_session.update_user_selected_organization(user.id, org.id)
    if superuser:
        from api.db.models import UserModel

        async with db_session.async_session() as s:
            (await s.get(UserModel, user.id)).is_superuser = True
            await s.commit()
    return await db_session.get_user_by_id(user.id), org


@pytest.fixture
def no_bootstrap(monkeypatch):
    async def skip(*_a, **_k):
        return None

    monkeypatch.setattr(
        "api.services.auth.depends.ensure_organization_bootstrapped", skip
    )


@asynccontextmanager
async def _client(user=None, **headers):
    from api.app import app

    if user is not None:
        token = create_jwt_token(user.id, user.email, user.password_version or 0)
        headers["Authorization"] = f"Bearer {token}"
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=headers
    ) as client:
        yield client


async def _log(org, **filters):
    rows, _ = await yvos_audit_db.page(org.id, limit=100, offset=0, **filters)
    return rows


def _today():
    day = datetime.now(UTC).date()
    return {"start": str(day - timedelta(days=1)), "end": str(day + timedelta(days=1))}


# ---------------------------------------------------------------------- #
# Coverage
# ---------------------------------------------------------------------- #
def _changing_routes():
    from api.app import app

    for route in app.routes:
        if isinstance(route, APIRoute):
            for method in route.methods - {"GET", "HEAD", "OPTIONS"}:
                yield method, route.path.removeprefix(API).rstrip("/")


def test_every_changing_route_is_logged_or_left_out_on_purpose():
    ruled = {(r.method, r.path.rstrip("/")) for r in audit_rules.RULES}
    missing = [
        f"{method} {path}"
        for method, path in _changing_routes()
        if (method, path) not in ruled
        and (method, path) not in audit_rules.NOT_LOGGED
        and not (path + "/").startswith(tuple(audit_rules.NOT_LOGGED_PREFIXES))
    ]
    assert not missing, (
        "Add these routes to RULES or NOT_LOGGED in "
        f"api/services/yvos/audit_rules.py: {sorted(missing)}"
    )


def test_rules_point_at_real_routes_kinds_and_labels():
    real = set(_changing_routes())
    client = type(yvos_audit_db)
    from api.db import yvos_audit_client as c

    kinds = {*c._TABLES, *c._PLATFORM_TABLES, *c._ORG_CONFIGS}
    for rule in audit_rules.RULES:
        assert (rule.method, rule.path.rstrip("/")) in real, rule
        assert rule.module in audit_rules.MODULES and rule.action in audit_rules.ACTIONS
        assert not rule.kind or rule.kind in kinds or hasattr(client, f"_{rule.kind}")
    for key in audit_rules.NOT_LOGGED:
        assert key in real, key


def test_first_matching_rule_is_the_exact_route():
    """A {placeholder} route must not swallow a fixed one listed after it."""
    for rule in audit_rules.RULES:
        found, _ = audit_rules.find(rule.method, rule.path)
        assert found.path == rule.path
    for method, path in audit_rules.NOT_LOGGED:
        assert audit_rules.find(method, path) is None, (method, path)


# ---------------------------------------------------------------------- #
# Differences and secrets
# ---------------------------------------------------------------------- #
def test_agent_changes_are_named_by_step_and_ignore_moving_boxes():
    after = json.loads(json.dumps(FLOW))
    after["nodes"][0]["position"] = {"x": 99, "y": 99}
    after["nodes"][0]["data"]["prompt"] = "Say namaste"
    assert changes({"definition": FLOW}, {"definition": after}) == [
        {
            "field": "Step “Greeting” › Prompt",
            "before": "Say hello",
            "after": "Say namaste",
            "secret": False,
        }
    ]


def test_secrets_are_reported_as_changed_but_never_shown():
    def item(n):
        return {
            "credentials": {"provider": "x", "api_key": f"sk-live-{n}"},
            "definition": {
                "url": f"https://h.example/a?api_key=url-secret-{n}&x=1",
                "config": {
                    "headers": {"X-Thing": f"header-secret-{n}"},
                    "customHeaders": [{"key": "X", "value": f"list-secret-{n}"}],
                    "fields": [{"name": "auth_token", "value": f"pair-secret-{n}"}],
                    "env": [{"clientSecret": f"camel-secret-{n}"}],
                },
            },
            "settings": {"max_tokens": n, "credential_uuid": f"uuid-{n}"},
        }

    found = changes(item(1), item(2))
    stored = json.dumps(found)
    assert "sk-live" not in stored and "-secret-" not in stored
    by_field = {c["field"]: c for c in found}
    assert by_field["Credentials › Api key"]["secret"] is True
    assert "Definition › Config › Headers › X Thing" in str(by_field) or any(
        "Headers" in f for f in by_field
    )
    # Ordinary settings that merely sound secret stay readable.
    assert by_field["Settings › Max tokens"]["after"] == "2"
    assert by_field["Settings › Credential uuid"]["after"] == "uuid-2"


# ---------------------------------------------------------------------- #
# Requests
# ---------------------------------------------------------------------- #
async def test_create_change_and_delete_are_logged_with_old_and_new(
    db_session, no_bootstrap
):
    user, org = await _person(db_session, "aud_folder")
    async with _client(user) as http:
        made = (await http.post(f"{API}/folder/", json={"name": "Sales"})).json()
        url = f"{API}/folder/{made['id']}"
        assert (await http.put(url, json={"name": "Clinic"})).status_code == 200
        # Same name again: nothing changed, so nothing is logged.
        assert (await http.put(url, json={"name": "Clinic"})).status_code == 200
        assert (await http.delete(url)).status_code == 200
        assert (await http.delete(url)).status_code == 404

    rows = await _log(org)
    assert [(r.module, r.action, r.resource_name) for r in rows] == [
        ("folders", "deleted", "Clinic"),
        ("folders", "updated", "Clinic"),
        ("folders", "created", "Sales"),
    ]
    assert {r.resource_id for r in rows} == {str(made["id"])}
    assert {(r.user_email, r.source) for r in rows} == {
        ("aud_folder@example.com", "dashboard")
    }
    assert rows[1].changes == [
        {"field": "Name", "before": "Sales", "after": "Clinic", "secret": False}
    ]


async def test_agent_save_and_publish(db_session, no_bootstrap):
    user, org = await _person(db_session, "aud_agent")
    async with _client(user) as http:
        res = await http.post(
            f"{API}/workflow/create/definition",
            json={"name": "Aria", "workflow_definition": FLOW},
        )
        assert res.status_code == 200, res.text
        url = f"{API}/workflow/{res.json()['id']}"
        flow = json.loads(json.dumps(FLOW))
        flow["nodes"][0]["data"]["prompt"] = "Say namaste"
        res = await http.put(url, json={"name": "Aria", "workflow_definition": flow})
        assert res.status_code == 200, res.text
        res = await http.post(f"{url}/publish", json={"version_name": "Diwali"})
        assert res.status_code == 200, res.text

    published, updated, created = await _log(org)
    assert (created.action, created.resource_name) == ("created", "Aria")
    assert [c["field"] for c in updated.changes] == ["Step “Greeting” › Prompt"]
    assert published.action == "published"
    assert {
        "field": "Version name",
        "before": None,
        "after": "Diwali",
        "secret": False,
    } in published.changes


async def test_credential_value_is_never_stored(db_session, no_bootstrap):
    user, org = await _person(db_session, "aud_cred")
    async with _client(user) as http:
        body = {
            "name": "CRM",
            "credential_type": "bearer_token",
            "credential_data": {"token": "super-secret-1"},
        }
        res = await http.post(f"{API}/credentials/", json=body)
        assert res.status_code == 200, res.text
        body["credential_data"] = {"token": "super-secret-2"}
        res = await http.put(f"{API}/credentials/{res.json()['uuid']}", json=body)
        assert res.status_code == 200, res.text
    rows = await _log(org)
    assert [r.action for r in rows] == ["updated", "created"]
    assert "super-secret" not in json.dumps([r.changes for r in rows])
    assert [c["secret"] for c in rows[0].changes] == [True]


async def test_api_key_use_is_marked_and_the_key_is_not_kept(db_session, no_bootstrap):
    user, org = await _person(db_session, "aud_key")
    async with _client(user) as http:
        key = (await http.post(f"{API}/user/api-keys", json={"name": "n8n"})).json()
    async with _client(**{"X-API-Key": key["api_key"]}) as http:
        assert (await http.post(f"{API}/folder/", json={"name": "A"})).is_success
    folder, made = await _log(org)
    assert (made.module, made.action, made.resource_name) == (
        "api_keys",
        "created",
        "n8n",
    )
    assert (folder.source, folder.api_key_prefix) == ("api_key", key["api_key"][:8])
    assert key["api_key"] not in json.dumps([folder.changes, made.changes])


async def test_sign_in_is_logged_and_a_wrong_password_is_not(db_session):
    user, org = await _person(db_session, "aud_login")
    async with _client() as http:
        for password in ("wrong-pass", "pass12345"):
            await http.post(
                f"{API}/auth/login", json={"email": user.email, "password": password}
            )
    (row,) = await _log(org)
    assert (row.module, row.action, row.user_id) == ("account", "signed_in", user.id)
    assert "pass12345" not in json.dumps([row.changes, row.meta])


async def test_role_change_names_the_member(db_session, no_bootstrap):
    owner, org = await _person(db_session, "aud_owner")
    member, _ = await _person(db_session, "aud_member", role="viewer", org=org)
    async with _client(owner) as http:
        res = await http.patch(
            f"{API}/team/members/{member.id}", json={"role": "admin"}
        )
        assert res.status_code == 200, res.text
    (row,) = await _log(org)
    assert (row.module, row.action, row.resource_name) == (
        "team",
        "updated",
        member.email,
    )
    assert row.changes[0]["before"] == "viewer" and row.changes[0]["after"] == "admin"


async def test_a_broken_log_never_breaks_the_request(
    db_session, no_bootstrap, monkeypatch
):
    user, org = await _person(db_session, "aud_broken")

    async def broken(*_a, **_k):
        raise RuntimeError("log is down")

    monkeypatch.setattr(yvos_audit_db, "add", broken)
    monkeypatch.setattr(yvos_audit_db, "snapshot", broken)
    async with _client(user) as http:
        made = await http.post(f"{API}/folder/", json={"name": "Sales"})
        assert made.status_code == 200 and made.json()["name"] == "Sales"
        renamed = await http.put(
            f"{API}/folder/{made.json()['id']}", json={"name": "Clinic"}
        )
        assert renamed.json()["name"] == "Clinic"


async def test_can_be_switched_off(db_session, no_bootstrap, monkeypatch):
    user, org = await _person(db_session, "aud_off")
    monkeypatch.setenv("YVOS_AUDIT_LOG", "false")
    async with _client(user) as http:
        assert (await http.post(f"{API}/folder/", json={"name": "S"})).is_success
    assert await _log(org) == []


# ---------------------------------------------------------------------- #
# AI assistants and the AI builder
# ---------------------------------------------------------------------- #
async def test_mcp_tool_change_is_logged(db_session, no_bootstrap):
    from fastmcp import Client

    from api.mcp_server import mcp
    from api.mcp_server.auth import builder_mcp_user

    audit.install_mcp_audit()
    user, org = await _person(db_session, "aud_mcp")
    async with _client(user) as http:
        made = await http.post(
            f"{API}/tools/",
            json={
                "name": "Look up",
                "description": "d",
                "category": "http_api",
                "definition": {
                    "schema_version": 1,
                    "type": "http_api",
                    "config": {"method": "GET", "url": "https://example.com/a"},
                },
            },
        )
        assert made.status_code == 200, made.text
    token = builder_mcp_user.set(user)
    try:
        async with Client(mcp) as client:
            result = await client.call_tool(
                "update_tool",
                {
                    "tool_uuid": made.json()["tool_uuid"],
                    "request": {"name": "Find customer"},
                },
            )
            assert result.structured_content["updated"] is True, result
            await client.call_tool("list_tools", {})
    finally:
        builder_mcp_user.reset(token)
    updated, created = await _log(org)
    assert (created.source, updated.source) == ("dashboard", "ai_builder")
    assert {"Look up", "Find customer"} <= {
        updated.changes[0]["before"],
        updated.changes[0]["after"],
    }


async def test_ai_builder_worker_edit_is_logged(db_session, monkeypatch):
    user, org = await _person(db_session, "aud_build")
    agent = await db_session.create_workflow("Aria", FLOW, user.id, org.id)

    async def found(_run_id):
        return org.id, user.id, agent.id

    monkeypatch.setattr(yvos_audit_db, "builder_run", found)

    async def process_builder_run(ctx, run_id):
        flow = json.loads(json.dumps(FLOW))
        flow["nodes"][1]["data"]["prompt"] = "Say thank you"
        await db_session.save_workflow_draft(agent.id, workflow_definition=flow)

    task = audit.audited_builder_run(process_builder_run)
    assert task.__qualname__ == process_builder_run.__qualname__
    await task({}, "run-1")
    (row,) = await _log(org)
    assert (row.source, row.user_email) == ("ai_builder", user.email)
    assert [c["field"] for c in row.changes] == ["Step “Goodbye” › Prompt"]


def test_worker_keeps_the_builder_job_name():
    from api.tasks.arq import WorkerSettings
    from api.tasks.function_names import FunctionNames

    names = {getattr(f, "name", None) for f in WorkerSettings.functions}
    assert FunctionNames.PROCESS_BUILDER_RUN in names


# ---------------------------------------------------------------------- #
# Reading the log
# ---------------------------------------------------------------------- #
async def test_list_filter_detail_and_other_workspaces(db_session, no_bootstrap):
    user, org = await _person(db_session, "aud_read")
    other, _ = await _person(db_session, "aud_other")
    async with _client(user) as http:
        for name in ("Alpha", "Beta", "50%"):
            await http.post(f"{API}/folder/", json={"name": name})
        params = {**_today(), "timezone": "Asia/Kolkata"}
        res = await http.get(f"{API}/audit-logs", params={**params, "page_size": 2})
        assert res.status_code == 200, res.text
        assert (res.json()["total"], len(res.json()["items"])) == (3, 2)

        async def total(**extra):
            res = await http.get(f"{API}/audit-logs", params={**params, **extra})
            return res.json()["total"]

        assert await total(search="alph") == 1
        assert await total(search="%") == 1
        assert await total(module="tools") == 0
        assert await total(action="created", user_id=user.id) == 3
        assert await total(user_id=other.id) == 0
        old = {"start": "2020-01-01", "end": "2020-01-02"}
        res = await http.get(f"{API}/audit-logs", params=old)
        assert res.json()["total"] == 0
        for bad in ({"module": "x"}, {"action": "x"}, {"timezone": "Mars"}):
            res = await http.get(f"{API}/audit-logs", params={**params, **bad})
            assert res.status_code == 400

        entry = (await _log(org))[0]
        detail = (await http.get(f"{API}/audit-logs/{entry.id}")).json()
        assert detail["changes"][0]["after"] == "50%"
        people = (await http.get(f"{API}/audit-logs/filters")).json()["users"]
        assert people == [{"value": str(user.id), "label": user.email}]
    async with _client(other) as http:
        assert (await http.get(f"{API}/audit-logs/{entry.id}")).status_code == 404
        res = await http.get(f"{API}/audit-logs", params=params)
        assert res.json()["total"] == 0


@pytest.mark.parametrize(
    "role,status", [("admin", 200), ("editor", 403), ("viewer", 403)]
)
async def test_only_admins_can_open_it(db_session, no_bootstrap, role, status):
    _, org = await _person(db_session, f"aud_boss_{role}")
    user, _ = await _person(db_session, f"aud_{role}", role=role, org=org)
    async with _client(user) as http:
        for path in ("", "/filters", "/exports", "/export.csv", "/1"):
            res = await http.get(f"{API}/audit-logs{path}", params=_today())
            assert res.status_code == (404 if (path, status) == ("/1", 200) else status)


async def test_export_is_safe_for_excel_and_listed(db_session, no_bootstrap):
    user, org = await _person(db_session, "aud_export")
    async with _client(user) as http:
        await http.post(f"{API}/folder/", json={"name": "=HYPERLINK(1)"})
        res = await http.get(f"{API}/audit-logs/export.csv", params=_today())
        assert res.status_code == 200, res.text
        rows = list(csv.reader(io.StringIO(res.text.lstrip("\ufeff"))))
        assert rows[1][1] == "'=HYPERLINK(1)" and rows[1][5] == user.email
        listed = (await http.get(f"{API}/audit-logs/exports")).json()["items"]
        assert [(e["user_email"], e["rows"]) for e in listed] == [(user.email, 1)]
        assert listed[0]["filters"]["start"] == _today()["start"]


async def test_platform_admin_acts_are_shown_without_their_name(
    db_session, no_bootstrap
):
    boss, _ = await _person(db_session, "aud_super", superuser=True)
    owner, org = await _person(db_session, "aud_customer")
    async with _client(boss) as http:
        res = await http.put(
            f"{API}/yvos/admin/customers/{org.id}/white-label", json={"enabled": True}
        )
        assert res.status_code == 200, res.text
        res = await http.post(f"{API}/yvos/admin/users/{owner.id}/login-as")
        assert res.status_code == 200, res.text
        as_owner = res.json()["token"]
    async with _client(Authorization=f"Bearer {as_owner}") as http:
        assert (await http.post(f"{API}/folder/", json={"name": "Fix"})).is_success
    async with _client(owner) as http:
        res = await http.get(f"{API}/audit-logs", params=_today())
        assert boss.email not in res.text
        items = res.json()["items"]
        assert [(i["action"], i["source"], i["user_email"]) for i in items] == [
            ("created", "support_login", owner.email),
            ("signed_in", "platform_admin", None),
            ("updated", "platform_admin", None),
        ]
        people = (await http.get(f"{API}/audit-logs/filters")).text
        assert boss.email not in people
        # Filtering by the admin's id must not give them away either.
        res = await http.get(
            f"{API}/audit-logs", params={**_today(), "user_id": boss.id}
        )
        assert res.json()["total"] == 0


async def test_an_entry_saves_on_a_session_that_expires_on_commit(
    db_session, async_session
):
    # The live sessions expire rows on commit; the shared fixture's do not, so
    # touching a saved row passes in other tests and fails on the server.
    _, org = await _person(db_session, "aud_expire")
    org_id = org.id
    async_session.sync_session.expire_on_commit = True
    await yvos_audit_db.add(
        organization_id=org_id, module="folders", action="created", source="dashboard"
    )
    rows, total = await yvos_audit_db.page(org_id, limit=5, offset=0)
    assert total == 1 and rows[0].module == "folders"
