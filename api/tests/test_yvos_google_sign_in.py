"""Sign in and sign up with Google (fork, add-only)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import pytest

from api.db.yvos_access_client import yvos_access_db
from api.services.yvos import google_sign_in as google
from api.tests.test_yvos_audit import (  # noqa: F401 - fixture
    API,
    _client,
    _person,
    no_bootstrap,
)
from api.tests.test_yvos_white_label import ADMIN, BRAND, MINE, _give
from api.utils.auth import decode_jwt_token, hash_password

GOOGLE = f"{API}/public/yvos/google"
CLIENT_ID = "123-abc.apps.googleusercontent.com"
VERIFIER = "v" * 43
OURS = urlparse(str(google.UI_APP_URL))
HOME = f"{OURS.scheme}://{OURS.netloc}"

pytestmark = pytest.mark.usefixtures("no_bootstrap")


@pytest.fixture
async def ready(db_session, monkeypatch):
    """Google sign-in set up, with a stand-in for Google's signature check."""
    monkeypatch.setenv("YVOS_AUTH_LIMITS", "false")
    await google.save_client_id(CLIENT_ID)
    answer = {"sub": "g-1", "email_verified": True, "name": "Asha Rao"}

    def check(token, client):
        assert (token, client) == ("signed-by-google", CLIENT_ID)
        return dict(answer)

    monkeypatch.setattr(google, "_check_with_google", check)
    yield answer
    await google.save_client_id(None)


async def _to_ticket(anon, answer, host=OURS.hostname, **changes):
    """Through Google and back: (address, ticket)."""
    challenge = hashlib.sha256(VERIFIER.encode()).hexdigest()
    r = await anon.post(f"{GOOGLE}/start", json={"host": host, "challenge": challenge})
    assert r.status_code == 200, r.text
    asked = parse_qs(urlparse(r.json()["url"]).query)
    assert asked["redirect_uri"] == [f"{HOME}/auth/google"]
    assert asked["client_id"] == [CLIENT_ID]
    answer.update({"nonce": asked["nonce"][0], **changes})
    body = {"state": asked["state"][0], "id_token": "signed-by-google"}
    r = await anon.post(f"{GOOGLE}/finish", json=body)
    if r.status_code != 200:
        return r, None
    # Works once.
    assert (await anon.post(f"{GOOGLE}/finish", json=body)).status_code == 400
    back = urlparse(r.json()["url"])
    assert back.path == "/auth/google"
    return f"{back.scheme}://{back.netloc}", parse_qs(back.query)["ticket"][0]


async def _complete(anon, ticket, verifier=VERIFIER, step="complete", **more):
    return await anon.post(
        f"{GOOGLE}/{step}", json={"ticket": ticket, "verifier": verifier, **more}
    )


async def test_new_person_gets_an_account_and_comes_back_to_it(db_session, ready):
    ready["email"] = "Gs_New@Example.com"
    async with _client() as anon:
        address, ticket = await _to_ticket(anon, ready)
        assert address == HOME
        r = await _complete(anon, ticket)
        assert r.status_code == 200, r.text
        made = r.json()
        assert (await _complete(anon, ticket)).status_code == 400  # once

        # Back again, also after the address at Google changed.
        _, ticket = await _to_ticket(anon, ready, email="gs_moved@example.com")
        again = (await _complete(anon, ticket)).json()
        assert again["user"]["id"] == made["user"]["id"]
    user = await db_session.get_user_by_email("gs_new@example.com")
    assert int(decode_jwt_token(made["token"])["sub"]) == user.id
    assert user.password_hash  # so blocking and "forgot password" work as usual
    async with _client(user) as client:
        assert (await client.get(MINE)).status_code == 200

    await yvos_access_db.block(user.id, "spam", user.id)
    async with _client() as anon:
        _, ticket = await _to_ticket(anon, ready)
        assert (await _complete(anon, ticket)).status_code == 403


async def test_account_with_a_password_asks_for_it_once(db_session, ready):
    person, _ = await _person(db_session, "gs_old")
    await db_session.change_user_password(
        person.id, person.password_version or 0, hash_password("rightpass1")
    )
    ready["email"] = person.email
    async with _client() as anon:
        _, ticket = await _to_ticket(anon, ready)
        r = (await _complete(anon, ticket)).json()
        assert r["token"] is None and r["password_for"] == person.email
        link = {"step": "link", "password": "wrongpass"}
        for _ in range(google.PASSWORD_TRIES - 1):
            assert (await _complete(anon, r["ticket"], **link)).status_code == 401
        link["password"] = "rightpass1"
        done = await _complete(anon, r["ticket"], **link)
        assert done.status_code == 200, done.text
        assert done.json()["user"]["id"] == person.id
        # From now on Google is enough.
        _, ticket = await _to_ticket(anon, ready)
        assert (await _complete(anon, ticket)).json()["user"]["id"] == person.id
        # Another Google account with the same email does not get in.
        _, ticket = await _to_ticket(anon, ready, sub="g-2")
        r = (await _complete(anon, ticket)).json()
        assert r["token"] is None
        r = await _complete(anon, r["ticket"], **link)
        assert r.status_code == 400 and "different Google account" in r.text


async def test_password_guesses_run_out(db_session, ready):
    person, _ = await _person(db_session, "gs_guess")
    ready["email"] = person.email
    async with _client() as anon:
        _, ticket = await _to_ticket(anon, ready)
        ticket = (await _complete(anon, ticket)).json()["ticket"]
        codes = [
            (await _complete(anon, ticket, step="link", password="nope")).status_code
            for _ in range(google.PASSWORD_TRIES + 1)
        ]
    assert codes == [401] * google.PASSWORD_TRIES + [400]


async def test_only_the_browser_that_started_can_finish(db_session, ready):
    ready["email"] = "gs_thief@example.com"
    async with _client() as anon:
        _, ticket = await _to_ticket(anon, ready)
        assert (await _complete(anon, ticket, "x" * 43)).status_code == 400
        assert (await _complete(anon, ticket)).status_code == 400  # used up
    assert await db_session.get_user_by_email("gs_thief@example.com") is None


@pytest.mark.parametrize(
    "changes",
    [{"nonce": "other"}, {"email_verified": False}, {"email": None}],
)
async def test_unusable_answers_from_google(ready, changes):
    ready["email"] = "gs_bad@example.com"
    async with _client() as anon:
        refused, ticket = await _to_ticket(anon, ready, **changes)
    assert ticket is None and refused.status_code == 400


async def test_a_token_google_did_not_sign_is_refused(ready, monkeypatch):
    monkeypatch.undo()
    with pytest.raises((ValueError, google.GoogleAuthError)):
        google._check_with_google("a.b.c", CLIENT_ID)


async def test_cancel_goes_back_to_sign_in(ready):
    async with _client() as anon:
        r = await anon.post(
            f"{GOOGLE}/start", json={"host": OURS.hostname, "challenge": "0" * 64}
        )
        state = parse_qs(urlparse(r.json()["url"]).query)["state"][0]
        r = await anon.post(f"{GOOGLE}/finish", json={"state": state})
        assert r.json()["url"] == f"{HOME}/auth/login"


async def _white_label(db_session):
    admin, _ = await _person(db_session, "gsw_admin", superuser=True)
    chosen, org = await _person(db_session, "gsw_chosen")
    async with _client(admin) as client:
        await _give(client, org)
    async with _client(chosen) as client:
        await client.put(MINE, json=BRAND)
    return chosen


async def test_white_label_addresses_have_no_google(db_session, ready):
    await _white_label(db_session)
    async with _client() as anon:
        for host, there in ((OURS.hostname, True), ("app.acme.in", False)):
            r = await anon.get(GOOGLE, params={"host": host})
            assert r.json()["available"] is there
        # Also not by asking the server directly.
        r = await anon.post(
            f"{GOOGLE}/start", json={"host": "app.acme.in", "challenge": "0" * 64}
        )
        assert r.status_code == 400 and "not available" in r.json()["detail"]


async def test_on_a_white_label_address(db_session, ready, monkeypatch):
    """Switched off for now (test above); must keep working for when it is on."""
    monkeypatch.setattr(google, "ON_CUSTOMER_ADDRESSES", True)
    chosen = await _white_label(db_session)
    ready["email"] = "gsw_new@example.com"
    async with _client() as anon:
        for host, there in (("app.acme.in", True), ("evil.example", False)):
            r = await anon.get(GOOGLE, params={"host": host})
            assert r.json()["available"] is there
        r = await anon.post(
            f"{GOOGLE}/start", json={"host": "evil.example", "challenge": "0" * 64}
        )
        assert r.status_code == 400

        address, ticket = await _to_ticket(anon, ready, host="app.acme.in")
        assert address == "https://app.acme.in"
        made = (await _complete(anon, ticket)).json()
    new = await db_session.get_user_by_id(made["user"]["id"])
    async with _client(new) as client:
        mine = (await client.get(MINE)).json()
        assert (mine["brand_name"], mine["inherited"]) == ("Acme Voice", True)
    async with _client(chosen) as client:
        rows = (await client.get(f"{MINE}/signups")).json()
        assert [a["owner_email"] for a in rows] == ["gsw_new@example.com"]
        await client.put(MINE, json={**BRAND, "allow_signup": False})

    ready.update({"sub": "g-9", "email": "gsw_closed@example.com"})
    async with _client() as anon:
        _, ticket = await _to_ticket(anon, ready, host="app.acme.in")
        assert (await _complete(anon, ticket)).status_code == 403
        monkeypatch.setattr(google, "ENABLE_SIGNUP", False)
        _, ticket = await _to_ticket(anon, ready)
        assert (await _complete(anon, ticket)).status_code == 403
    assert await db_session.get_user_by_email("gsw_closed@example.com") is None


async def test_only_a_platform_admin_sets_it_up(db_session):
    admin, _ = await _person(db_session, "gss_admin", superuser=True)
    other, _ = await _person(db_session, "gss_other")
    url = f"{ADMIN}/google-sign-in"
    async with _client(other) as client:
        assert (await client.get(url)).status_code == 403
        r = await client.put(url, json={"client_id": CLIENT_ID})
        assert r.status_code == 403
    async with _client(admin) as client:
        assert (
            await client.put(url, json={"client_id": "GOCSPX-x"})
        ).status_code == 400
        r = await client.put(url, json={"client_id": f" {CLIENT_ID} "})
        assert r.json() == {
            "client_id": CLIENT_ID,
            "return_address": f"{HOME}/auth/google",
        }
        today = datetime.now(UTC).date().isoformat()
        r = await client.get(f"{API}/audit-logs", params={"start": today, "end": today})
        assert r.status_code == 200, r.text
        log = r.json()["items"]
        assert log[0]["module"] == "platform" and log[0]["action"] == "updated"
        r = await client.put(url, json={"client_id": ""})
        assert r.json()["client_id"] is None
    async with _client() as anon:
        r = await anon.get(GOOGLE, params={"host": OURS.hostname})
        assert r.json()["available"] is False
        r = await anon.post(
            f"{GOOGLE}/start", json={"host": OURS.hostname, "challenge": "0" * 64}
        )
        assert r.status_code == 400
