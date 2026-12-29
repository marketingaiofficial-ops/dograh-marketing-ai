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
