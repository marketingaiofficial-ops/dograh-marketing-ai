"""YourVoiceOS team invitations and role changes (api/routes/team_invites.py)."""

from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from api.routes import team_invites
from api.routes.team_invites import router
from api.routes.workspace import router as workspace_router
from api.services.auth import depends as auth
from api.services.membership import service


@pytest.fixture
async def client(db_session, db_connection, monkeypatch):
    monkeypatch.setattr(
        db_session,
        "async_session",
        async_sessionmaker(
            bind=db_connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        ),
    )
    monkeypatch.setattr(auth, "AUTH_PROVIDER", "local")
    monkeypatch.setattr(service, "AUTH_PROVIDER", "local")
    monkeypatch.setattr(auth, "decode_jwt_token", lambda token: {"sub": token})
    monkeypatch.setattr(auth, "ensure_organization_bootstrapped", AsyncMock())
    # Fast hashing; the real bcrypt is exercised by Dograh's own auth tests.
    monkeypatch.setattr(team_invites, "hash_password", lambda p: f"hashed:{p}")
    app = FastAPI()
    app.include_router(router)
    app.include_router(workspace_router)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        yield http


def headers(user):
    return {"Authorization": f"Bearer {user.id}"}


async def make_user(db, email):
    return await db.create_user_with_email(email=email, password_hash="x")


async def workspace(db, owner, name="Acme"):
    org = await db.create_organization_with_owner(name=name, owner_user_id=owner.id)
    await db.update_user_selected_organization(owner.id, org.id)
    return org


async def member(db, org, email, role):
    user = await make_user(db, email)
    await db.add_organization_member(user.id, org.id, role)
    await db.update_user_selected_organization(user.id, org.id)
    return user


async def invite(client, user, email, role="editor"):
    return await client.post(
        "/team/invitations",
        headers=headers(user),
        json={"email": email, "role": role},
    )


async def test_invite_signup_joins_only_the_inviting_workspace(client, db_session):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    org = await workspace(db, owner)

    res = await invite(client, owner, "New@Example.com", "editor")
    assert res.status_code == 200, res.text
    created = res.json()
    assert created["delivery"] == "link"
    assert created["email"] == "new@example.com"
    token = created["token"]
    assert created["accept_path"] == f"/invite/{token}"

    listed = await client.get("/team/invitations", headers=headers(owner))
    assert [i["email"] for i in listed.json()["invitations"]] == ["new@example.com"]
    assert listed.json()["invitations"][0]["invited_by_email"] == "owner@example.com"

    lookup = await client.get("/team/invitations/lookup", params={"token": token})
    assert lookup.status_code == 200
    assert lookup.json() == {
        "workspace_name": "Acme",
        "email": "new@example.com",
        "role": "editor",
        "invited_by_email": "owner@example.com",
        "account_exists": False,
    }

    signup = await client.post(
        "/team/invitations/signup",
        json={"token": token, "password": "password123", "name": "New"},
    )
    assert signup.status_code == 200, signup.text
    new_id = signup.json()["user"]["id"]
    assert signup.json()["user"]["organization_id"] == org.id
    assert signup.json()["token"]
    assert await db.get_membership_role(new_id, org.id) == "editor"
    memberships = await db.list_user_memberships(new_id)
    assert [m.organization_id for m in memberships] == [org.id]

    # Used once only.
    again = await client.post(
        "/team/invitations/signup",
        json={"token": token, "password": "password123"},
    )
    assert again.status_code == 404
    gone = await client.get("/team/invitations", headers=headers(owner))
    assert gone.json()["invitations"] == []


async def test_existing_account_accepts_only_with_matching_email(client, db_session):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    org = await workspace(db, owner)
    invitee = await make_user(db, "invitee@example.com")
    own = await workspace(db, invitee, "Invitee's own")
    stranger = await make_user(db, "stranger@example.com")
    await workspace(db, stranger, "Stranger's")

    token = (await invite(client, owner, "invitee@example.com", "viewer")).json()[
        "token"
    ]
    lookup = await client.get("/team/invitations/lookup", params={"token": token})
    assert lookup.json()["account_exists"] is True

    # Someone who only has the link cannot use it.
    wrong = await client.post(
        "/team/invitations/accept", headers=headers(stranger), json={"token": token}
    )
    assert wrong.status_code == 403
    assert await db.get_membership_role(stranger.id, org.id) is None

    # Nor can they create the account for that email.
    taken = await client.post(
        "/team/invitations/signup", json={"token": token, "password": "password123"}
    )
    assert taken.status_code == 409

    ok = await client.post(
        "/team/invitations/accept", headers=headers(invitee), json={"token": token}
    )
    assert ok.status_code == 200, ok.text
    assert ok.json() == {
        "id": org.id,
        "stack_team_id": None,
        "name": "Acme",
        "role": "viewer",
    }
    # Keeps their own workspace and can switch back.
    roles = {
        m.organization_id: m.role for m in await db.list_user_memberships(invitee.id)
    }
    assert roles == {own.id: "owner", org.id: "viewer"}
    access = await client.get("/user/access", headers=headers(invitee))
    assert access.json()["workspace"]["id"] == org.id
    assert len(access.json()["workspaces"]) == 2


async def test_cannot_invite_above_own_role_or_existing_member(client, db_session):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    org = await workspace(db, owner)
    admin = await member(db, org, "admin@example.com", "admin")
    editor = await member(db, org, "editor@example.com", "editor")

    # "owner" is never offered: only Admin, Developer and Member.
    assert (await invite(client, admin, "x@example.com", "owner")).status_code == 422
    assert (await invite(client, admin, "x@example.com", "admin")).status_code == 200
    assert (await invite(client, owner, "y@example.com", "owner")).status_code == 422
    assert (await invite(client, editor, "z@example.com", "viewer")).status_code == 403
    assert (await invite(client, owner, "z@example.com", "boss")).status_code == 422
    dup = await invite(client, owner, "EDITOR@example.com", "viewer")
    assert dup.status_code == 409

    # Re-inviting the same email replaces the open invitation.
    first = (await invite(client, owner, "r@example.com")).json()["token"]
    second = (await invite(client, owner, "r@example.com", "viewer")).json()["token"]
    stale = await client.get("/team/invitations/lookup", params={"token": first})
    assert stale.status_code == 404
    fresh = await client.get("/team/invitations/lookup", params={"token": second})
    assert fresh.json()["role"] == "viewer"

    # API keys cannot add people.
    res = await client.post(
        "/team/invitations",
        headers={**headers(owner), "X-API-Key": "k"},
        json={"email": "k@example.com", "role": "viewer"},
    )
    assert res.status_code in (401, 403)


async def test_revoke_and_unknown_tokens(client, db_session):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    await workspace(db, owner)
    other_owner = await make_user(db, "other@example.com")
    await workspace(db, other_owner, "Other")

    created = (await invite(client, owner, "a@example.com")).json()
    # Another workspace cannot revoke it.
    res = await client.delete(
        f"/team/invitations/{created['id']}", headers=headers(other_owner)
    )
    assert res.status_code == 404
    res = await client.delete(
        f"/team/invitations/{created['id']}", headers=headers(owner)
    )
    assert res.status_code == 204
    lookup = await client.get(
        "/team/invitations/lookup", params={"token": created["token"]}
    )
    assert lookup.status_code == 404
    bogus = await client.get("/team/invitations/lookup", params={"token": "nope"})
    assert bogus.status_code == 404


async def test_change_member_role(client, db_session):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    org = await workspace(db, owner)
    admin = await member(db, org, "admin@example.com", "admin")
    viewer = await member(db, org, "viewer@example.com", "viewer")
    co_owner = await member(db, org, "co@example.com", "owner")

    res = await client.patch(
        f"/team/members/{viewer.id}", headers=headers(admin), json={"role": "editor"}
    )
    assert res.status_code == 200, res.text
    assert res.json()["role"] == "editor"
    assert await db.get_membership_role(viewer.id, org.id) == "editor"

    # Nobody hands out "owner" here (only Admin, Developer, Member), and an
    # admin cannot touch an owner.
    res = await client.patch(
        f"/team/members/{viewer.id}", headers=headers(admin), json={"role": "owner"}
    )
    assert res.status_code == 422
    res = await client.patch(
        f"/team/members/{co_owner.id}", headers=headers(admin), json={"role": "viewer"}
    )
    assert res.status_code == 403

    # Viewers cannot change roles at all.
    res = await client.patch(
        f"/team/members/{admin.id}", headers=headers(viewer), json={"role": "viewer"}
    )
    assert res.status_code == 403

    # The last owner cannot be demoted.
    res = await client.patch(
        f"/team/members/{co_owner.id}", headers=headers(owner), json={"role": "admin"}
    )
    assert res.status_code == 200
    res = await client.patch(
        f"/team/members/{owner.id}", headers=headers(owner), json={"role": "admin"}
    )
    assert res.status_code == 409
    assert await db.get_membership_role(owner.id, org.id) == "owner"

    res = await client.patch(
        "/team/members/999999", headers=headers(owner), json={"role": "viewer"}
    )
    assert res.status_code == 404


async def test_stack_auth_is_left_to_dograh(client, db_session, monkeypatch):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    await workspace(db, owner)
    monkeypatch.setattr(service, "AUTH_PROVIDER", "stack")
    res = await client.get("/team/invitations/lookup", params={"token": "x"})
    assert res.status_code == 409


async def test_email_delivery_sends_and_hides_the_token(
    client, db_session, monkeypatch
):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    org = await workspace(db, owner)
    sent = []

    async def fake_send(**kwargs):
        sent.append(kwargs)

    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM", "team@example.com")
    monkeypatch.setattr(team_invites, "send_invitation_email", fake_send)

    res = await client.get("/team/invitations/delivery", headers=headers(owner))
    assert res.json()["delivery"] == "email"
    res = await invite(client, owner, "mail@example.com", "viewer")
    assert res.status_code == 200, res.text
    assert res.json()["delivery"] == "email"
    assert res.json()["token"] is None
    assert sent[0]["to"] == "mail@example.com"
    assert sent[0]["workspace"] == "Acme"
    # The emailed token is the one stored.
    lookup = await client.get(
        "/team/invitations/lookup", params={"token": sent[0]["token"]}
    )
    assert lookup.status_code == 200

    async def failing_send(**kwargs):
        raise OSError("smtp down")

    monkeypatch.setattr(team_invites, "send_invitation_email", failing_send)
    res = await invite(client, owner, "fail@example.com", "viewer")
    assert res.status_code == 502
    pending = await db.list_pending_organization_invitations(org.id)
    assert [i.email for i in pending] == ["mail@example.com"]


async def test_link_delivery_without_smtp(client, db_session, monkeypatch):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    await workspace(db, owner)
    monkeypatch.delenv("SMTP_HOST", raising=False)
    res = await client.get("/team/invitations/delivery", headers=headers(owner))
    assert res.json()["delivery"] == "link"


async def test_create_more_workspaces(client, db_session, monkeypatch):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    first = await workspace(db, owner)
    lonely = await make_user(db, "lonely@example.com")
    monkeypatch.setattr(team_invites, "ensure_organization_bootstrapped", AsyncMock())

    res = await client.post(
        "/team/workspaces", headers=headers(owner), json={"name": "  Client   A "}
    )
    assert res.status_code == 200, res.text
    created = res.json()
    assert created["name"] == "Client A" and created["role"] == "owner"
    roles = {
        m.organization_id: m.role for m in await db.list_user_memberships(owner.id)
    }
    assert roles == {first.id: "owner", created["id"]: "owner"}
    access = await client.get("/user/access", headers=headers(owner))
    assert access.json()["workspace"]["id"] == created["id"]

    # Someone with no workspace at all can create one.
    res = await client.post(
        "/team/workspaces", headers=headers(lonely), json={"name": "Mine"}
    )
    assert res.status_code == 200

    res = await client.post(
        "/team/workspaces", headers=headers(owner), json={"name": "   "}
    )
    assert res.status_code == 422

    # Developers and Members can't add workspaces; an Admin can.
    for email, role, expected in (
        ("dev@example.com", "editor", 403),
        ("member@example.com", "viewer", 403),
        ("admin@example.com", "admin", 200),
    ):
        person = await member(db, first, email, role)
        res = await client.post(
            "/team/workspaces", headers=headers(person), json={"name": "Side"}
        )
        assert res.status_code == expected, (role, res.text)

    monkeypatch.setattr(team_invites, "MAX_OWNED_WORKSPACES", 2)
    res = await client.post(
        "/team/workspaces", headers=headers(owner), json={"name": "Third"}
    )
    assert res.status_code == 409


@pytest.fixture
def notices(monkeypatch):
    """Capture the best-effort notification emails (accepted / role changed)."""
    from api.services.yvos import emails

    sent = []

    async def fake_notify(to, email):
        sent.append((to, email.subject))
        return True

    monkeypatch.setattr(emails, "notify", fake_notify)
    return sent


async def test_inviter_hears_when_the_invitation_is_accepted(
    client, db_session, notices
):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    await workspace(db, owner, "Acme")
    token = (await invite(client, owner, "joiner@example.com")).json()["token"]
    joiner = await make_user(db, "joiner@example.com")
    res = await client.post(
        "/team/invitations/accept", headers=headers(joiner), json={"token": token}
    )
    assert res.status_code == 200, res.text
    assert notices == [("owner@example.com", "joiner@example.com joined Acme")]


async def test_member_hears_when_their_role_changes(client, db_session, notices):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    org = await workspace(db, owner, "Acme")
    viewer = await member(db, org, "v@example.com", "viewer")
    res = await client.patch(
        f"/team/members/{viewer.id}", headers=headers(owner), json={"role": "editor"}
    )
    assert res.status_code == 200, res.text
    assert notices == [("v@example.com", "Your role in Acme is now Developer")]
    # Same role again: no email.
    await client.patch(
        f"/team/members/{viewer.id}", headers=headers(owner), json={"role": "editor"}
    )
    assert len(notices) == 1


async def test_only_admin_developer_and_member_can_be_given(client, db_session):
    db = db_session
    owner = await make_user(db, "owner@example.com")
    org = await workspace(db, owner)
    analyst = await member(db, org, "an@example.com", "analyst")
    for role in ("owner", "analyst"):
        res = await invite(client, owner, f"{role}@example.com", role)
        assert res.status_code == 422, res.text
        assert res.json()["detail"] == "Choose Admin, Developer or Member."
        res = await client.patch(
            f"/team/members/{analyst.id}", headers=headers(owner), json={"role": role}
        )
        assert res.status_code == 422
    # An existing analyst keeps working and can be moved to one of the three.
    assert await db.get_membership_role(analyst.id, org.id) == "analyst"
    for role in ("admin", "editor", "viewer"):
        res = await client.patch(
            f"/team/members/{analyst.id}", headers=headers(owner), json={"role": role}
        )
        assert res.status_code == 200, res.text
        assert (
            await invite(client, owner, f"new-{role}@example.com", role)
        ).status_code == 200
