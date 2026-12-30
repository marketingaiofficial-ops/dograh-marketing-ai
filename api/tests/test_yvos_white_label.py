"""White label for one chosen customer, who fills in their own brand (fork, add-only)."""

from __future__ import annotations

import httpx
import pytest

from api.db.yvos_models import YvosInvoiceModel
from api.services.yvos import branding
from api.tests.test_yvos_audit import (  # noqa: F401 - fixture
    API,
    _client,
    _person,
    no_bootstrap,
)

ADMIN = f"{API}/yvos/admin"
MINE = f"{API}/yvos/branding"
BRAND = {
    "brand_name": "Acme Voice",
    "primary_color": "#1A73E8",
    "support_email": "help@acme.in",
    "privacy_url": "https://acme.in/privacy",
    "terms_url": "https://acme.in/terms",
    "custom_domain": "app.acme.in",
    "hide_powered_by": True,
}

pytestmark = pytest.mark.usefixtures("no_bootstrap")


async def _give(client, org, enabled=True):
    r = await client.put(
        f"{ADMIN}/customers/{org.id}/white-label", json={"enabled": enabled}
    )
    assert r.status_code == 200, r.text


async def test_one_customer_gets_it_and_fills_in_their_own_brand(db_session):
    admin, _ = await _person(db_session, "wls_admin", superuser=True)
    chosen, org = await _person(db_session, "wls_chosen")
    other, _ = await _person(db_session, "wls_other")
    async with _client(chosen) as client:
        assert (await client.put(MINE, json=BRAND)).status_code == 403
        assert (await client.get(f"{MINE}/domain-check")).status_code == 403
    async with _client(admin) as client:
        await _give(client, org)

    async with _client(chosen) as client:
        r = await client.put(MINE, json=BRAND)
        assert r.status_code == 200, r.text
        assert {k: r.json()[k] for k in BRAND} == BRAND
        shown = (
            await client.get(f"{API}/public/yvos/branding?host=app.acme.in")
        ).json()
        assert shown["brand_name"] == "Acme Voice"
        assert shown["privacy_url"] == BRAND["privacy_url"]
        assert shown["terms_url"] == BRAND["terms_url"]
        assert shown["support_email"] is None  # stays private
    async with _client(other) as client:  # nobody else gets it
        assert (await client.get(MINE)).json()["white_label_enabled"] is False
        assert (await client.put(MINE, json=BRAND)).status_code == 403

    async with _client(admin) as client:
        await _give(client, org, False)
    async with _client(chosen) as client:
        assert (await client.put(MINE, json=BRAND)).status_code == 403


@pytest.mark.parametrize(
    "link",
    [
        "http://acme.in/privacy",
        "javascript:alert(1)",
        "acme.in/privacy",
        "https://",
        "https://acme.in/a b",
        "https://[bad",
        "https://acme.in/" + "a" * 500,
    ],
)
def test_links_must_be_plain_https(link):
    for field in ("privacy_url", "terms_url"):
        with pytest.raises(branding.BrandingError):
            branding.clean_branding({field: link})


async def test_the_domain_check_says_what_is_wrong(db_session, monkeypatch):
    owner, org = await _person(db_session, "wld_customer")
    await branding.set_enabled(org.id, True)
    url = MINE
    addresses: list[str] = []
    asked: list[str] = []
    answer = httpx.Response(200, json={"white_label_enabled": False})

    async def fake_addresses(domain):
        return addresses

    def reply(request):
        asked.append(str(request.url))
        return answer

    real = httpx.AsyncClient

    async with _client(owner) as client:
        assert (await client.get(f"{url}/domain-check")).status_code == 400
        await client.put(url, json=BRAND)
        monkeypatch.setattr(branding, "_public_addresses", fake_addresses)
        monkeypatch.setattr(
            branding.httpx,
            "AsyncClient",
            lambda **kw: real(transport=httpx.MockTransport(reply), **kw),
        )

        async def status():
            r = await client.get(f"{url}/domain-check")
            assert r.status_code == 200, r.text
            return r.json()["status"]

        assert await status() == "not_found"
        addresses = ["10.0.0.5"]
        assert await status() == "not_connected" and asked == []  # never contacted
        addresses = ["104.16.1.1"]
        assert await status() == "connected"
        assert asked == ["https://app.acme.in/api/v1/public/yvos/branding"]
        answer = httpx.Response(200, text="<html>parked</html>")
        assert await status() == "not_connected"
        answer = httpx.Response(302, headers={"location": "https://acme.in"})
        assert await status() == "not_connected"


# ---------------------------------------------------------------------- #
# The platform's own address, and emails in the customer's name
# ---------------------------------------------------------------------- #
class _Settings:
    organization_id = 7
    white_label_enabled = True
    custom_domain = "voice.example.com"
    branding = {
        "brand_name": "Acme Voice",
        "primary_color": "#ffe066",
        "support_email": "help@acme.in",
    }


async def test_a_customer_cannot_claim_the_platforms_own_address(monkeypatch):
    from unittest.mock import AsyncMock

    import pytest

    from api.services.yvos import branding

    monkeypatch.setattr(branding, "UI_APP_URL", "https://Voice.example.com")
    monkeypatch.setattr(branding, "yvos_db", AsyncMock())
    branding.yvos_db.get_org_settings.return_value = _Settings()
    branding.yvos_db.get_org_settings_by_domain.return_value = _Settings()

    with pytest.raises(branding.BrandingError, match="own address"):
        await branding.save_branding(7, {"custom_domain": "voice.example.com"})
    branding.yvos_db.upsert_org_settings.assert_not_awaited()
    # Even if such a row exists, everybody's sign-in page stays ours.
    assert await branding.public_branding_for_host("voice.example.com:443") == {}
    assert await branding.public_branding_for_host("other.example.com") != {}


async def test_emails_wear_the_brand_only_while_white_label_is_on(monkeypatch):
    from unittest.mock import AsyncMock

    from api.services.yvos import branding, emails

    monkeypatch.setenv("SMTP_FROM", "YourVoiceOS <team@example.com>")
    monkeypatch.setattr(branding, "yvos_db", AsyncMock())
    settings = _Settings()
    branding.yvos_db.get_org_settings.return_value = settings
    plain = emails.welcome(name=None, workspace="Shop", joined_by_invite=True)

    message = plain.branded(await branding.email_brand(7)).message("a@example.com")
    assert "YourVoiceOS" not in message.as_string()
    assert "YOURVOICEOS" not in message.as_string()
    assert message["Subject"] == "Welcome to Acme Voice"
    assert message["From"] == "Acme Voice <team@example.com>"
    assert message["Reply-To"] == "help@acme.in"
    # Dark text on a light brand colour.
    assert "color:#111111" in message.get_body(("html",)).get_content()

    settings.white_label_enabled = False
    assert plain.branded(await branding.email_brand(7)) is plain
    branding.yvos_db.get_org_settings.side_effect = RuntimeError("database away")
    assert await branding.email_brand(7) is None
    assert await branding.email_brand(None) is None


def test_brand_name_is_one_line_of_text():
    from api.services.yvos.branding import clean_branding

    assert clean_branding({"brand_name": " Acme\r\nBcc: x "})["brand_name"] == (
        "Acme Bcc: x"
    )


async def test_email_links_use_the_customers_domain_only_once_it_works(monkeypatch):
    from unittest.mock import AsyncMock

    from api.services.yvos import branding, emails

    monkeypatch.setattr(branding, "yvos_db", AsyncMock())
    monkeypatch.setattr(branding, "_domain_works", {})
    monkeypatch.setattr(emails, "UI_APP_URL", "https://ours.example.com")
    branding.yvos_db.get_org_settings.return_value = _Settings()
    status = AsyncMock(return_value="not_connected")
    monkeypatch.setattr(branding, "_domain_status", status)
    invite = emails.invitation(
        workspace="Shop",
        role="viewer",
        inviter=None,
        url=emails.app_url("/invite/abc"),
    )

    async def link() -> str:
        return invite.branded(await branding.email_brand(7)).button_url

    assert await link() == "https://ours.example.com/invite/abc"
    status.return_value = "connected"
    assert await link() == "https://ours.example.com/invite/abc"  # remembered
    branding._domain_works.clear()
    assert await link() == "https://voice.example.com/invite/abc"
    branding._domain_works.clear()
    status.side_effect = RuntimeError("no network")
    assert await link() == "https://ours.example.com/invite/abc"
    assert status.await_count == 3


# ---------------------------------------------------------------------- #
# The Whitelabel section of the admin panel
# ---------------------------------------------------------------------- #
async def _invoice(db_session, org, number, total):
    async with db_session.async_session() as s:
        s.add(
            YvosInvoiceModel(
                organization_id=org.id,
                number=number,
                taxable_paise=total,
                total_paise=total,
            )
        )
        await s.commit()


async def test_admin_section_shows_only_white_label_customers(db_session, monkeypatch):
    admin, _ = await _person(db_session, "wla_admin", superuser=True)
    chosen, org = await _person(db_session, "wla_chosen")
    other, other_org = await _person(db_session, "wla_other")
    await _invoice(db_session, org, "WLA-1", 11800)
    await _invoice(db_session, org, "WLA-2", 5900)
    await _invoice(db_session, other_org, "WLA-3", 100)

    async def connected(domain):
        return "connected"

    monkeypatch.setattr(branding, "_domain_status", connected)
    async with _client(admin) as client:
        r = await client.get(f"{ADMIN}/customers/{org.id}/domain-check")
        assert r.status_code == 400  # white label is off
        await _give(client, org)
        r = await client.get(f"{ADMIN}/customers/{org.id}/domain-check")
        assert r.status_code == 400  # no domain saved
    async with _client(chosen) as client:
        assert (await client.put(MINE, json=BRAND)).status_code == 200

    async with _client(admin) as client:
        rows = (await client.get(f"{ADMIN}/white-label/customers")).json()
        ids = [c["organization_id"] for c in rows]
        assert org.id in ids and other_org.id not in ids
        mine = rows[ids.index(org.id)]
        for field in ("brand_name", "primary_color", "support_email", "custom_domain"):
            assert mine[field] == BRAND[field]
        assert (mine["invoices"], mine["invoiced_paise"]) == (2, 17700)
        assert mine["owner_email"] == chosen.email

        r = await client.get(f"{ADMIN}/customers/{org.id}/domain-check")
        assert r.json() == {"domain": "app.acme.in", "status": "connected"}

        async def user_ids(**params):
            r = await client.get(f"{ADMIN}/users", params={"limit": 200, **params})
            return {u["id"] for u in r.json()["users"]}

        assert {chosen.id, other.id} <= await user_ids()
        white = await user_ids(white_label=True)
        assert chosen.id in white and other.id not in white
        assert chosen.id in await user_ids(white_label=True, role="owner")
        assert chosen.id not in await user_ids(white_label=True, role="viewer")

        async def numbers(**params):
            r = await client.get(f"{ADMIN}/invoices", params=params)
            assert r.status_code == 200, r.text
            return [i["number"] for i in r.json()["invoices"]], r.json()["total"]

        found, _ = await numbers(limit=200)
        assert {"WLA-1", "WLA-2", "WLA-3"} <= set(found)
        found, _ = await numbers(limit=200, white_label=True)
        assert "WLA-1" in found and "WLA-3" not in found
        assert await numbers(organization_id=org.id) == (["WLA-2", "WLA-1"], 2)
        assert await numbers(organization_id=org.id, limit=1, offset=1) == (
            ["WLA-1"],
            2,
        )

        await _give(client, org, enabled=False)
        rows = (await client.get(f"{ADMIN}/white-label/customers")).json()
        assert org.id not in [c["organization_id"] for c in rows]
        assert chosen.id not in await user_ids(white_label=True)
        assert "WLA-1" not in (await numbers(limit=200, white_label=True))[0]


async def test_admin_section_is_for_platform_admins_only(db_session):
    person, org = await _person(db_session, "wla_nosy")
    async with _client(person) as client:
        for path in (
            "white-label/customers",
            "invoices",
            f"customers/{org.id}/domain-check",
            "users?white_label=true",
        ):
            assert (await client.get(f"{ADMIN}/{path}")).status_code == 403, path


# ---------------------------------------------------------------------- #
# Sign-up on a white-label customer's own address
# ---------------------------------------------------------------------- #
SIGNUP = f"{API}/public/yvos/signup"


async def _sign_up(anon, email, **more):
    r = await anon.post(
        SIGNUP, json={"email": email, "password": "newpass12345", **more}
    )
    return r


async def test_sign_up_on_a_brands_address_keeps_the_brand(db_session, monkeypatch):
    admin, _ = await _person(db_session, "wlu_admin", superuser=True)
    chosen, org = await _person(db_session, "wlu_chosen")
    stranger, _ = await _person(db_session, "wlu_other")
    async with _client(admin) as client:
        await _give(client, org)
    async with _client(chosen) as client:
        assert (await client.put(MINE, json=BRAND)).json()["allow_signup"] is True

    async def connected(domain):
        return "not_connected"

    monkeypatch.setattr(branding, "_domain_status", connected)
    async with _client() as anon:
        r = await _sign_up(anon, "wlu_new@example.com", host="App.Acme.in:443")
        assert r.status_code == 200, r.text
        new_org = r.json()["user"]["organization_id"]
        assert new_org != org.id  # their own workspace
        r2 = await _sign_up(anon, "wlu_ours@example.com", host="ours.example")
        plain_org = r2.json()["user"]["organization_id"]
        assert (await _sign_up(anon, "wlu_new@example.com")).status_code == 409

    new = await db_session.get_user_by_email("wlu_new@example.com")
    plain = await db_session.get_user_by_email("wlu_ours@example.com")
    async with _client(new) as client:
        mine = (await client.get(MINE)).json()
        assert (mine["brand_name"], mine["inherited"]) == ("Acme Voice", True)
        assert mine["white_label_enabled"] is False and mine["custom_domain"] is None
        assert (await client.put(MINE, json=BRAND)).status_code == 403
        assert (await client.get(f"{MINE}/signups")).json() == []
    async with _client(plain) as client:
        mine = (await client.get(MINE)).json()
        assert mine["brand_name"] is None and mine["inherited"] is False
    assert (await branding.email_brand(new_org))["brand_name"] == "Acme Voice"
    assert await branding.email_brand(plain_org) is None

    async with _client(chosen) as client:
        rows = (await client.get(f"{MINE}/signups")).json()
        assert [(a["organization_id"], a["owner_email"]) for a in rows] == [
            (new_org, "wlu_new@example.com")
        ]
    async with _client(stranger) as client:
        assert (await client.get(f"{MINE}/signups")).json() == []
    async with _client(admin) as client:
        rows = (await client.get(f"{ADMIN}/customers")).json()
        under = {c["organization_id"]: c["signed_up_under"] for c in rows}
        assert under[new_org] == org.id and under[plain_org] is None
        made = next(c for c in rows if c["organization_id"] == new_org)
        assert (made["members"], made["owner_email"]) == (1, "wlu_new@example.com")
        rows = (await client.get(f"{ADMIN}/white-label/customers")).json()
        assert next(c for c in rows if c["organization_id"] == org.id)["signups"] == 1

        # Without white label the brand is gone everywhere.
        await _give(client, org, enabled=False)
    async with _client(new) as client:
        mine = (await client.get(MINE)).json()
        assert mine["brand_name"] is None and mine["inherited"] is False
    assert await branding.email_brand(new_org) is None


async def test_a_brand_can_close_its_sign_up(db_session, monkeypatch):
    admin, _ = await _person(db_session, "wlc_admin", superuser=True)
    chosen, org = await _person(db_session, "wlc_chosen")
    async with _client(admin) as client:
        await _give(client, org)
    async with _client(chosen) as client:
        r = await client.put(MINE, json={**BRAND, "allow_signup": False})
        assert r.json()["allow_signup"] is False
    async with _client() as anon:
        shown = await anon.get(f"{API}/public/yvos/branding?host=app.acme.in")
        assert shown.json()["allow_signup"] is False
        r = await _sign_up(anon, "wlc_new@example.com", host="app.acme.in")
        assert r.status_code == 403
        assert await db_session.get_user_by_email("wlc_new@example.com") is None
        # The platform switch closes it for everybody.
        monkeypatch.setattr("api.routes.auth.ENABLE_SIGNUP", False)
        r = await _sign_up(anon, "wlc_new@example.com")
        assert r.status_code == 403
