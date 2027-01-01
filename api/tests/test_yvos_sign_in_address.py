"""Every white-label address is a panel of its own (fork, add-only)."""

from __future__ import annotations

import pytest

from api.db.yvos_client import yvos_db
from api.services.yvos import brand_signup, branding, google_sign_in, login_as
from api.tests.test_yvos_audit import (  # noqa: F401 - fixture
    API,
    _client,
    _person,
    no_bootstrap,
)
from api.tests.test_yvos_google_sign_in import (  # noqa: F401 - fixture
    _complete,
    _to_ticket,
    ready,
)

ASK = f"{API}/yvos/sign-in-address"
OURS = "voice.ours.test"

pytestmark = pytest.mark.usefixtures("no_bootstrap")


@pytest.fixture
async def panel(db_session, monkeypatch):
    """A white-label customer whose address opens, with one own customer."""

    class Panel:
        works = True

    async def opens(_domain):
        return Panel.works

    monkeypatch.setattr(branding, "_opens_dashboard", opens)
    Panel.owner, Panel.org = await _person(db_session, "sa_owner")
    Panel.domain = "app.sa-acme.in"
    await yvos_db.upsert_org_settings(
        Panel.org.id,
        white_label_enabled=True,
        custom_domain=Panel.domain,
        branding={"brand_name": "Acme Voice"},
    )
    Panel.client, Panel.client_org = await _person(db_session, "sa_client")
    await brand_signup.remember(Panel.client_org.id, Panel.org.id)
    yield Panel
    await yvos_db.upsert_org_settings(
        Panel.org.id, white_label_enabled=False, custom_domain=None
    )


async def _ask(user, host, **headers):
    async with _client(user) as client:
        r = await client.post(ASK, json={"host": host}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_customers_address_takes_only_its_own_people(db_session, panel):
    ours, _ = await _person(db_session, "sa_ours")
    admin, _ = await _person(db_session, "sa_admin", superuser=True)
    helper, _ = await _person(db_session, "sa_helper", role="member", org=panel.org)
    for person in (panel.owner, helper, panel.client):
        assert (await _ask(person, f"{panel.domain}:443"))["allowed"] is True
    for person in (ours, admin):
        answer = await _ask(person, panel.domain)
        assert answer["allowed"] is False
        assert answer["detail"] == "There is no account for this email on this address."
        assert answer["sign_in_at"] is None


async def test_our_address_sends_a_panels_customers_to_the_panel(db_session, panel):
    ours, _ = await _person(db_session, "sa_ours2")
    admin, _ = await _person(db_session, "sa_admin2", superuser=True)
    for person in (ours, admin, panel.owner):  # the owner is never locked out
        assert (await _ask(person, OURS))["allowed"] is True
    answer = await _ask(panel.client, OURS)
    assert answer["allowed"] is False
    assert answer["sign_in_at"] == f"https://{panel.domain}"
    assert "Acme Voice" in answer["detail"]


async def test_nobody_is_sent_to_an_address_that_does_not_open(panel):
    panel.works = False
    assert (await _ask(panel.client, OURS))["allowed"] is True
    panel.works = True
    await yvos_db.upsert_org_settings(panel.org.id, white_label_enabled=False)
    assert (await _ask(panel.client, OURS))["allowed"] is True


async def test_someone_in_both_gets_the_workspace_of_the_address(db_session, panel):
    both, ours = await _person(db_session, "sa_both")
    await db_session.add_user_to_organization(
        both.id, panel.client_org.id, role="member"
    )
    assert (await _ask(both, panel.domain))["allowed"] is True
    both = await db_session.get_user_by_id(both.id)
    assert both.selected_organization_id == panel.client_org.id
    assert (await _ask(both, OURS))["allowed"] is True
    both = await db_session.get_user_by_id(both.id)
    assert both.selected_organization_id == ours.id


async def test_log_in_as_still_shows_a_panels_customer(db_session, panel):
    admin, _ = await _person(db_session, "sa_admin3", superuser=True)
    made = await login_as.login_as(admin, panel.client.id)
    answer = await _ask(panel.client, OURS, Authorization=f"Bearer {made['token']}")
    assert answer["allowed"] is True


async def test_a_workspace_made_in_a_panel_stays_there(panel):
    for person in (panel.client, panel.owner):
        async with _client(person) as client:
            r = await client.post(f"{API}/team/workspaces", json={"name": "Branch"})
        assert r.status_code == 200, r.text
        assert await brand_signup.brand_owner_of(r.json()["id"]) == panel.org.id


async def test_google_follows_the_same_rule(
    db_session,
    panel,
    ready,  # noqa: F811
    monkeypatch,
):
    monkeypatch.setattr(google_sign_in, "ON_CUSTOMER_ADDRESSES", True)
    ours, _ = await _person(db_session, "sa_google")
    async with _client() as anon:
        # Our customer at the panel: refused before any password is asked.
        _, ticket = await _to_ticket(anon, ready, panel.domain, email=ours.email)
        r = await _complete(anon, ticket)
        assert r.status_code == 403 and "no account" in r.json()["detail"]
        # The panel's customer on our address: sent to theirs.
        _, ticket = await _to_ticket(anon, ready, email=panel.client.email)
        r = await _complete(anon, ticket)
        assert r.status_code == 403 and panel.domain in r.json()["detail"]
        # Somebody new signs up at the panel, and belongs only there.
        _, ticket = await _to_ticket(
            anon, ready, panel.domain, email="sa_new@example.com", sub="g-sa-new"
        )
        r = await _complete(anon, ticket)
        assert r.status_code == 200, r.text
        _, ticket = await _to_ticket(anon, ready)
        assert (await _complete(anon, ticket)).status_code == 403
        _, ticket = await _to_ticket(anon, ready, panel.domain)
        assert (await _complete(anon, ticket)).status_code == 200


async def test_not_open_to_strangers(db_session):
    async with _client() as anon:
        assert (await anon.post(ASK, json={"host": OURS})).status_code == 401
