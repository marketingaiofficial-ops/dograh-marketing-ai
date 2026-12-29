"""White label for one chosen customer, who fills in their own brand (fork, add-only)."""

from __future__ import annotations

import httpx
import pytest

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
