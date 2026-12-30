"""Platform admins adding customers, blocking people and making admins, and
the activity of the whole platform (YourVoiceOS fork, add-only)."""

from __future__ import annotations

import pytest

from api.db.models import APIKeyModel, UserModel
from api.db.yvos_access_client import yvos_access_db
from api.services.yvos import account_emails
from api.tests.test_yvos_audit import (  # noqa: F401 - fixture
    API,
    _client,
    _log,
    _person,
    no_bootstrap,
)

ADMIN = f"{API}/yvos/admin"

pytestmark = pytest.mark.usefixtures("no_bootstrap")


@pytest.fixture(autouse=True)
def no_email(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)


async def _login(client, email, password="pass12345"):
    return await client.post(
        f"{API}/auth/login", json={"email": email, "password": password}
    )


async def _users(client, **params):
    r = await client.get(f"{ADMIN}/users", params=params)
    assert r.status_code == 200, r.text
    return {u["email"]: u for u in r.json()["users"]}


# ---------------------------------------------------------------------- #
# Who may use these routes
# ---------------------------------------------------------------------- #
async def test_only_signed_in_platform_admins_may_change_access(db_session):
    admin, org = await _person(db_session, "ac_admin", superuser=True)
    customer, customer_org = await _person(db_session, "ac_customer")
    _, key = await db_session.create_api_key(org.id, "admin key", created_by=admin.id)
    changes = [
        ("POST", "/customers", {"name": "X", "owner_email": "x@example.com"}),
        (
            "POST",
            f"/customers/{customer_org.id}/owner-invitation",
            {"owner_email": "x@example.com"},
        ),
        ("POST", f"/users/{customer.id}/block", {"reason": "x"}),
        ("POST", f"/users/{customer.id}/unblock", None),
        ("PUT", f"/users/{customer.id}/platform-admin", {"enabled": True}),
    ]
    async with _client(customer) as client:
        for method, path, body in changes:
            r = await client.request(method, f"{ADMIN}{path}", json=body)
            assert r.status_code == 403, path
        assert (await client.get(f"{ADMIN}/activity")).status_code == 403
        assert (await client.get(f"{ADMIN}/activity/filters")).status_code == 403
    # A platform admin's API key can read, but never change who gets in.
    async with _client(**{"X-API-Key": key}) as client:
        for method, path, body in changes:
            r = await client.request(method, f"{ADMIN}{path}", json=body)
            assert r.status_code == 403, path
    assert not (await db_session.get_user_by_id(customer.id)).is_superuser
    assert not await yvos_access_db.is_blocked(customer.id)


# ---------------------------------------------------------------------- #
# Blocking
# ---------------------------------------------------------------------- #
async def test_block_closes_every_way_in_and_unblock_restores(db_session, monkeypatch):
    admin, admin_org = await _person(db_session, "bl_admin", superuser=True)
    person, org = await _person(db_session, "bl_person")
    colleague, _ = await _person(db_session, "bl_colleague", role="admin", org=org)
    key, raw = await db_session.create_api_key(org.id, "theirs", created_by=person.id)
    old, raw_old = await db_session.create_api_key(
        org.id, "deleted before", created_by=person.id
    )
    await db_session.archive_api_key(old.id)
    late, _ = await db_session.create_api_key(org.id, "later", created_by=person.id)
    _, raw_other = await db_session.create_api_key(
        org.id, "colleague's", created_by=colleague.id
    )
    whoami = f"{API}/user/auth/user"

    # An open password reset link must not be a way back in.
    from datetime import UTC, datetime, timedelta

    from api.db.yvos_client import yvos_db

    await yvos_db.create_password_reset(
        person.id,
        account_emails._hash("reset-token"),
        datetime.now(UTC) + timedelta(hours=1),
    )

    async with _client(admin) as staff, _client(person) as session, _client() as anon:
        assert (await session.get(whoami)).status_code == 200
        r = await staff.post(
            f"{ADMIN}/users/{person.id}/block", json={"reason": "  spam calls "}
        )
        assert r.status_code == 200, r.text

        assert (await session.get(whoami)).status_code == 401
        assert (await _login(anon, person.email)).status_code == 401
        for key_ in (raw, raw_old):
            r = await anon.get(whoami, headers={"X-API-Key": key_})
            assert r.status_code == 401
        r = await anon.get(whoami, headers={"X-API-Key": raw_other})
        assert r.status_code == 200  # Colleagues are not affected.
        with pytest.raises(account_emails.ResetError):
            await account_emails.confirm_reset("reset-token", "newpass12345")
        r = await anon.post(
            f"{API}/auth/signup",
            json={"email": person.email, "password": "newpass12345"},
        )
        assert r.status_code in (403, 409)

        shown = await _users(staff, status="blocked")
        assert list(shown) == [person.email]
        assert shown[person.email]["blocked_reason"] == "spam calls"
        r = await staff.post(
            f"{ADMIN}/users/{person.id}/block", json={"reason": "again"}
        )
        assert r.status_code == 409

        # A key somebody deletes while the person is blocked stays deleted.
        await db_session.archive_api_key(late.id)

        r = await staff.post(f"{ADMIN}/users/{person.id}/unblock")
        assert r.status_code == 200, r.text
        assert (await _login(anon, person.email)).status_code == 200
        assert (await session.get(whoami)).status_code == 401  # Old session is over.
        r = await anon.get(whoami, headers={"X-API-Key": raw})
        assert r.status_code == 200
        r = await staff.post(f"{ADMIN}/users/{person.id}/unblock")
        assert r.status_code == 409

    async with db_session.async_session() as s:
        states = {
            k.id: k.is_active
            for k in [
                await s.get(APIKeyModel, i, populate_existing=True)
                for i in (key.id, old.id, late.id)
            ]
        }
    assert states == {key.id: True, old.id: False, late.id: False}

    entries = await _log(admin_org, module="platform")
    assert [e.action for e in entries] == ["unblocked", "blocked"]
    assert entries[1].resource_name == person.email
    assert "spam calls" in str(entries[1].changes)
    assert "hash" not in str(entries[1].changes).lower()


async def test_block_rules(db_session):
    admin, _ = await _person(db_session, "br_admin", superuser=True)
    other, _ = await _person(db_session, "br_other", superuser=True)
    async with _client(admin) as client:
        for user_id in (admin.id, other.id):
            r = await client.post(
                f"{ADMIN}/users/{user_id}/block", json={"reason": "x"}
            )
            assert r.status_code == 409
        r = await client.post(f"{ADMIN}/users/99999999/block", json={"reason": "x"})
        assert r.status_code == 404
        r = await client.post(f"{ADMIN}/users/{other.id}/block", json={"reason": "  "})
        assert r.status_code == 422


# ---------------------------------------------------------------------- #
# Platform admins
# ---------------------------------------------------------------------- #
async def test_make_and_remove_platform_admin(db_session):
    admin, admin_org = await _person(db_session, "pa_admin", superuser=True)
    person, _ = await _person(db_session, "pa_person")
    url = f"{ADMIN}/users/{person.id}/platform-admin"
    async with _client(admin) as client, _client(person) as theirs:
        assert (await theirs.get(f"{ADMIN}/users")).status_code == 403
        assert (await client.put(url, json={"enabled": True})).status_code == 200
        assert (await theirs.get(f"{ADMIN}/users")).status_code == 200
        assert set(await _users(client, status="admins")) >= {admin.email, person.email}

        # Nobody changes their own, so the last admin can't remove themselves.
        r = await client.put(
            f"{ADMIN}/users/{admin.id}/platform-admin", json={"enabled": False}
        )
        assert r.status_code == 409

        assert (await client.put(url, json={"enabled": False})).status_code == 200
        assert (await theirs.get(f"{ADMIN}/users")).status_code == 403
        r = await client.put(
            f"{ADMIN}/users/99999999/platform-admin", json={"enabled": True}
        )
        assert r.status_code == 404

        await client.post(f"{ADMIN}/users/{person.id}/block", json={"reason": "x"})
        assert (await client.put(url, json={"enabled": True})).status_code == 409
    entries = await _log(admin_org, module="platform", action="updated")
    assert len(entries) == 2


# ---------------------------------------------------------------------- #
# Adding a customer
# ---------------------------------------------------------------------- #
async def test_add_customer_for_somebody_with_an_account(db_session):
    admin, _ = await _person(db_session, "ca_admin", superuser=True)
    owner, first_org = await _person(db_session, "ca_owner")
    async with _client(admin) as client:
        r = await client.post(
            f"{ADMIN}/customers",
            json={"name": "  Second   shop ", "owner_email": "CA_owner@Example.com"},
        )
        assert r.status_code == 200, r.text
        made = r.json()
        assert made["name"] == "Second shop" and made["invite_url"] is None
        org_id = made["organization_id"]
        assert await db_session.get_membership_role(owner.id, org_id) == "owner"
        # Their own screen stays on the workspace they had open.
        fresh = await db_session.get_user_by_id(owner.id)
        assert fresh.selected_organization_id == first_org.id
        r = await client.post(
            f"{ADMIN}/customers/{org_id}/owner-invitation",
            json={"owner_email": "someone@example.com"},
        )
        assert r.status_code == 409

        await client.post(f"{ADMIN}/users/{owner.id}/block", json={"reason": "x"})
        r = await client.post(
            f"{ADMIN}/customers", json={"name": "Third", "owner_email": owner.email}
        )
        assert r.status_code == 409


async def test_add_customer_for_somebody_new(db_session):
    admin, _ = await _person(db_session, "cn_admin", superuser=True)
    async with _client(admin) as client, _client() as anon:
        r = await client.post(
            f"{ADMIN}/customers",
            json={"name": "New clinic", "owner_email": "wrong@example.com"},
        )
        assert r.status_code == 200, r.text
        first = r.json()
        org_id = first["organization_id"]
        assert "/invite/" in first["invite_url"] and first["emailed"] is False

        rows = (await client.get(f"{ADMIN}/customers")).json()
        row = next(c for c in rows if c["organization_id"] == org_id)
        assert row["owner_email"] is None
        assert row["invited_owner_email"] == "wrong@example.com"

        # A typing mistake: the new link replaces the old one.
        r = await client.post(
            f"{ADMIN}/customers/{org_id}/owner-invitation",
            json={"owner_email": "Right@example.com"},
        )
        second = r.json()
        assert second["owner_email"] == "right@example.com"
        old, new = (x["invite_url"].rsplit("/", 1)[1] for x in (first, second))
        lookup = f"{API}/team/invitations/lookup"
        assert (await anon.get(lookup, params={"token": old})).status_code == 404
        r = await anon.get(lookup, params={"token": new})
        assert r.json()["role"] == "owner"
        detail = (await client.get(f"{ADMIN}/customers/{org_id}")).json()
        assert detail["invited_owner_email"] == "right@example.com"

        r = await anon.post(
            f"{API}/team/invitations/signup",
            json={"token": new, "name": "Right", "password": "pass12345"},
        )
        assert r.status_code == 200, r.text
        user = await db_session.get_user_by_email("right@example.com")
        assert await db_session.get_membership_role(user.id, org_id) == "owner"
        detail = (await client.get(f"{ADMIN}/customers/{org_id}")).json()
        assert detail["invited_owner_email"] is None
        member = next(m for m in detail["members"] if m["user_id"] == user.id)
        assert member["opens_here"] is True
        # Their last used workspace is what "Log in as" opens.
        await db_session.update_user_selected_organization(user.id, None)
        detail = (await client.get(f"{ADMIN}/customers/{org_id}")).json()
        member = next(m for m in detail["members"] if m["user_id"] == user.id)
        assert member["opens_here"] is False
        r = await client.post(
            f"{ADMIN}/customers/{org_id}/owner-invitation",
            json={"owner_email": "late@example.com"},
        )
        assert r.status_code == 409

        entries = (
            await client.get(f"{ADMIN}/activity", params={"organization_id": org_id})
        ).json()["entries"]
        assert [(e["module"], e["action"]) for e in entries][-2:] == [
            ("team", "invited"),
            ("workspace", "created"),
        ]
        assert first["invite_url"] not in str(entries) and old not in str(entries)


async def test_add_customer_checks_what_was_typed(db_session):
    admin, _ = await _person(db_session, "ct_admin", superuser=True)
    async with _client(admin) as client:
        for body in (
            {"name": "  ", "owner_email": "a@example.com"},
            {"name": "x" * 81, "owner_email": "a@example.com"},
            {"name": "Fine", "owner_email": "not an email"},
        ):
            r = await client.post(f"{ADMIN}/customers", json=body)
            assert r.status_code == 422, body
        r = await client.post(
            f"{ADMIN}/customers/99999999/owner-invitation",
            json={"owner_email": "a@example.com"},
        )
        assert r.status_code == 404


async def test_a_failed_email_still_gives_the_link(db_session, monkeypatch):
    admin, _ = await _person(db_session, "ce_admin", superuser=True)

    async def fail(**_):
        raise OSError("mail server is down")

    monkeypatch.setattr("api.services.yvos.access.email_enabled", lambda: True)
    monkeypatch.setattr("api.services.yvos.access.send_invitation_email", fail)
    async with _client(admin) as client:
        body = {"name": "A", "owner_email": "ce_new@example.com"}
        r = await client.post(f"{ADMIN}/customers", json=body)
        assert r.status_code == 200
        assert r.json()["emailed"] is False and r.json()["invite_url"]


# ---------------------------------------------------------------------- #
# Activity
# ---------------------------------------------------------------------- #
async def test_activity_covers_every_workspace_and_filters(db_session):
    admin, admin_org = await _person(db_session, "at_admin", superuser=True)
    one, org_one = await _person(db_session, "at_one")
    two, org_two = await _person(db_session, "at_two")
    for person in (one, two):
        async with _client(person) as client:
            r = await client.post(f"{API}/folder/", json={"name": f"F{person.id}"})
            assert r.status_code in (200, 201), r.text
    async with _client(admin) as client:

        async def seen(**params):
            r = await client.get(f"{ADMIN}/activity", params=params)
            assert r.status_code == 200, r.text
            return r.json()

        both = await seen(module="folders", limit=200)
        mine = [e for e in both["entries"] if e["user_email"] in (one.email, two.email)]
        assert [e["organization_id"] for e in mine] == [org_two.id, org_one.id]
        assert all(e["organization_name"] for e in mine)

        only = await seen(organization_id=org_one.id)
        assert {e["organization_id"] for e in only["entries"]} == {org_one.id}
        assert (await seen(person="AT_two@"))["total"] == 1
        assert (await seen(person="at_two@", source="platform_admin"))["total"] == 0
        for zone in ("Asia/Kolkata", "Asia/Calcutta"):
            assert (await seen(person="at_two@", start="2020-01-01", timezone=zone))[
                "total"
            ] == 1
        assert (await seen(person="at_two@", end="2020-01-01"))["total"] == 0

        for bad in (
            {"start": "2026-02-02", "end": "2026-02-01"},
            {"start": "2026-02-02", "timezone": "Mars/Base"},
            {"end": "9999-12-31"},
        ):
            r = await client.get(f"{ADMIN}/activity", params=bad)
            assert r.status_code == 400, bad
        filters = (await client.get(f"{ADMIN}/activity/filters")).json()
        assert {"value": "blocked", "label": "Blocked"} in filters["actions"]


async def test_removed_admin_cannot_change_others(db_session):
    """Two admins removing each other at once must leave one."""
    from api.db.yvos_access_client import AccessChangeError

    first, _ = await _person(db_session, "ra_first", superuser=True)
    second, _ = await _person(db_session, "ra_second", superuser=True)
    await yvos_access_db.set_platform_admin(second.id, False, by_user_id=first.id)
    with pytest.raises(AccessChangeError):
        await yvos_access_db.set_platform_admin(first.id, False, by_user_id=second.id)
    async with db_session.async_session() as s:
        assert (await s.get(UserModel, first.id)).is_superuser
