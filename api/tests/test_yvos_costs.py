"""YourVoiceOS (fork): provider cost per call, profit report, rate card and
platform keys shared with customer workspaces (locked by the key guard)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from api.db.yvos_client import yvos_db
from api.services.yvos import billing, costs, key_guard, platform_keys

ONE_MINUTE_CALL = {
    "call_duration_seconds": 60,
    "stt": {"SarvamSTTService#0|||saaras:v3": 58},
    "tts": {"SarvamTTSService#0|||bulbul:v3": 420},
    "llm": {
        "GoogleLLMService#0|||gemini-2.5-flash": {
            "prompt_tokens": 18000,
            "completion_tokens": 300,
            "total_tokens": 18300,
        }
    },
}


def _rates():
    return [
        costs.Rate("phone", "*", "Phone", Decimal(42)),
        costs.Rate("stt", "saaras", "Saaras", Decimal(49)),
        costs.Rate("tts", "bulbulv3", "Bulbul v3", Decimal(300)),
        costs.Rate("tts", "bulbulv4", "Bulbul v4", Decimal(200)),
        costs.Rate("llm", "gemini25flash", "Flash", Decimal(2700), Decimal(22500)),
        costs.Rate("llm", "gemini25flashlite", "Lite", Decimal(900), Decimal(3600)),
    ]


# ---------------------------------------------------------------------- #
# cost engine
# ---------------------------------------------------------------------- #
def test_one_minute_phone_call_is_priced_per_service():
    cost, detail = costs.run_cost(ONE_MINUTE_CALL, "vobiz", _rates())
    # phone 42 + stt 49*58/60 + tts 300*0.42 + llm (2700*18000+22500*300)/1e6
    # = 42 + 47.37 + 126 + 55.35 = 270.72 -> rounded up
    assert cost == 271
    kinds = {line["kind"]: line["paise"] for line in detail["lines"]}
    assert kinds == {"phone": 42.0, "stt": 47.3667, "tts": 126.0, "llm": 55.35}
    assert "unpriced" not in detail


def test_longest_match_wins_and_unknown_models_are_flagged():
    usage = {
        "call_duration_seconds": 30,
        "llm": {"x|||gemini-2.5-flash-lite": {"prompt_tokens": 1_000_000}},
        "tts": {"x|||some-new-voice": 1000},
    }
    cost, detail = costs.run_cost(usage, "smallwebrtc", _rates())
    assert cost == 900  # Flash-Lite input price, not Flash; no phone line on web
    assert detail["lines"][0]["rate"] == "Lite"
    assert detail["unpriced"] == [{"kind": "tts", "model": "some-new-voice"}]


def test_gemini_live_audio_tokens_use_the_audio_price():
    live = costs.Rate(
        "llm",
        "gemini38live",
        "Gemini 3.8 Live",
        Decimal(6750),
        Decimal(40500),
        Decimal(27000),
        Decimal(108000),
    )
    usage = {
        "call_duration_seconds": 60,
        "llm": {
            "GeminiLiveLLMService#0|||gemini-3.8-live": {
                "prompt_tokens": 100_000,
                "completion_tokens": 4_000,
                "total_tokens": 104_000,
                "input_audio_tokens": 6_000,
                "output_audio_tokens": 1_000,
            }
        },
    }
    cost, detail = costs.run_cost(usage, "vobiz", [*_rates(), live])
    # text in 94k*6750 + audio in 6k*27000 + text out 3k*40500 + audio out 1k*108000
    # = 634.5 + 162 + 121.5 + 108 = 1026 paise; plus phone 42
    assert cost == 1068
    assert detail["lines"][1]["rate"] == "Gemini 3.8 Live"
    assert "unpriced" not in detail
    # A rate without audio prices keeps pricing audio tokens as text.
    plain = costs.Rate("llm", "gemini38live", "x", Decimal(6750), Decimal(40500))
    assert costs.run_cost(usage, "web", [plain])[0] == 837  # 675 + 162


def test_bad_usage_values_never_break_pricing():
    usage = {
        "call_duration_seconds": "n/a",
        "stt": {"a|||saaras": None},
        "llm": {"b": 3},
    }
    assert costs.run_cost(usage, "vobiz", _rates()) == (0, {"lines": []})
    assert costs.run_cost(None, None, []) == (0, {"lines": []})


def test_own_keys_cost_nothing_and_a_missing_rate_card_is_unknown():
    run = {"usage_info": ONE_MINUTE_CALL, "mode": "vobiz"}
    own = type("A", (), {"platform_pays_providers": False})()
    ours = type("A", (), {"platform_pays_providers": True})()
    assert billing.provider_cost(run, own, _rates())[0] == 0
    assert billing.provider_cost(run, ours, None) == (None, None)
    assert billing.provider_cost(run, ours, _rates())[0] == 271


# ---------------------------------------------------------------------- #
# helpers
# ---------------------------------------------------------------------- #
async def _make_user(db_session, slug: str, superuser: bool = False):
    user, _ = await db_session.get_or_create_user_by_provider_id(f"{slug}_user")
    org, _ = await db_session.get_or_create_organization_by_provider_id(
        f"{slug}_org", user.id
    )
    await db_session.update_user_selected_organization(user.id, org.id)
    user = await db_session.get_user_by_id(user.id)
    if superuser:
        user.is_superuser = True
    return user, org


@asynccontextmanager
async def _client(user, superuser: bool = False):
    from fastapi import HTTPException

    from api.app import app
    from api.services.auth.depends import get_superuser, get_user

    async def as_user():
        return user

    async def as_superuser():
        if not superuser:
            raise HTTPException(
                status_code=403, detail="Superuser privileges required."
            )
        return user

    app.dependency_overrides[get_user] = as_user
    app.dependency_overrides[get_superuser] = as_superuser
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_user, None)
        app.dependency_overrides.pop(get_superuser, None)


async def _plan(price_paise=500):
    return await yvos_db.save_plan(
        None,
        name="Pay as you go",
        price_per_minute_paise=price_paise,
        billing_increment_seconds=1,
        is_default=True,
        is_active=True,
    )


async def _call(db_session, user, org, usage, mode="vobiz"):
    wf = await db_session.create_workflow(
        f"wf-{mode}-{usage.get('call_duration_seconds')}",
        {"nodes": [], "edges": []},
        user.id,
        org.id,
    )
    run = await db_session.create_workflow_run(
        "run", wf.id, mode, user.id, organization_id=org.id
    )
    await db_session.update_workflow_run(
        run.id, is_completed=True, usage_info=usage, state="completed"
    )
    return run


# ---------------------------------------------------------------------- #
# charging records cost; profit report
# ---------------------------------------------------------------------- #
async def test_sweep_records_provider_cost_from_the_seeded_rate_card(db_session):
    seeded = {(r.kind, r.match) for r in await yvos_db.list_rates()}
    assert {("phone", "*"), ("stt", "saaras"), ("tts", "bulbulv3")} <= seeded

    user, org = await _make_user(db_session, "yv_cost")
    await _plan(500)
    await billing.enable_billing(org.id, opening_credit_paise=10000)
    run = await _call(db_session, user, org, ONE_MINUTE_CALL)
    await billing.sweep()

    rows, _ = await yvos_db.list_ledger(org.id)
    entry = next(r for r in rows if r.workflow_run_id == run.id)
    assert entry.amount_paise == -500  # customer price unchanged
    assert entry.cost_paise == 271  # seeded rates match the unit test card
    assert {line["kind"] for line in entry.cost_detail["lines"]} == {
        "phone",
        "stt",
        "tts",
        "llm",
    }


async def test_profit_report_and_admin_routes(db_session):
    admin, admin_org = await _make_user(db_session, "yv_profit_admin", superuser=True)
    user, org = await _make_user(db_session, "yv_profit_cust")
    await _plan(500)
    await billing.enable_billing(org.id, opening_credit_paise=10000)
    await _call(db_session, user, org, ONE_MINUTE_CALL)
    await billing.sweep()

    async with _client(admin, superuser=True) as client:
        res = await client.get("/api/v1/yvos/admin/profit?days=7")
        assert res.status_code == 200, res.text
        body = res.json()
        mine = next(c for c in body["customers"] if c["organization_id"] == org.id)
        assert mine["revenue_paise"] == 500
        assert mine["cost_paise"] == 271
        assert mine["margin_paise"] == 229
        assert body["cost_by_service_paise"]["tts"] >= 126
        assert body["gateway_fee_bps"] == 236

        res = await client.post(
            "/api/v1/yvos/admin/rates",
            json={
                "kind": "tts",
                "match": "bulbul:v2",
                "label": "Sarvam bulbul v2",
                "price_in_paise": 150,
            },
        )
        assert res.status_code == 200, res.text
        rate = res.json()
        assert rate["unit"] == "per 1,000 characters"
        dup = await client.post("/api/v1/yvos/admin/rates", json={**rate, "id": None})
        assert dup.status_code in (400, 422)
        res = await client.put(
            f"/api/v1/yvos/admin/rates/{rate['id']}",
            json={
                "kind": "tts",
                "match": "bulbul:v2",
                "label": "Sarvam bulbul v2",
                "price_in_paise": 175.5,
            },
        )
        assert res.json()["price_in_paise"] == 175.5
        assert (
            await client.delete(f"/api/v1/yvos/admin/rates/{rate['id']}")
        ).status_code == 200

        # Turning "we pay the providers" off makes later calls cost nothing.
        res = await client.put(
            f"/api/v1/yvos/admin/customers/{org.id}/provider-costs",
            json={"platform_pays_providers": False},
        )
        assert res.json()["platform_pays_providers"] is False
    run = await _call(
        db_session, user, org, {**ONE_MINUTE_CALL, "call_duration_seconds": 61}
    )
    await billing.sweep()
    rows, _ = await yvos_db.list_ledger(org.id)
    assert next(r for r in rows if r.workflow_run_id == run.id).cost_paise == 0

    async with _client(user) as client:
        for path in ("/profit", "/rates", f"/customers/{org.id}/platform-keys"):
            res = await client.get(f"/api/v1/yvos/admin{path}")
            assert res.status_code == 403, path


async def test_customers_never_see_cost_in_their_own_ledger(db_session):
    user, org = await _make_user(db_session, "yv_cost_hidden")
    await _plan(500)
    await billing.enable_billing(org.id, opening_credit_paise=10000)
    await _call(db_session, user, org, ONE_MINUTE_CALL)
    await billing.sweep()
    async with _client(user) as client:
        res = await client.get("/api/v1/yvos/billing/ledger")
        assert res.status_code == 200
        assert "cost" not in res.text


# ---------------------------------------------------------------------- #
# platform keys + guard
# ---------------------------------------------------------------------- #
@pytest.fixture(autouse=True)
def _fresh_guard_cache():
    key_guard.forget()
    yield
    key_guard.forget()


def _sel(connection):
    return {"provider_connection_uuid": connection.uuid, "settings": {}}


async def test_shared_key_is_copied_locked_synced_and_removable(db_session):
    admin, admin_org = await _make_user(db_session, "yv_keys_admin", superuser=True)
    user, org = await _make_user(db_session, "yv_keys_cust")
    sarvam = await db_session.create_provider_connection(
        admin_org.id,
        name="Sarvam main",
        provider="sarvam",
        credentials={"api_key": "sk-platform-secret"},
        connection_settings={},
    )
    google = await db_session.create_provider_connection(
        admin_org.id,
        name="Gemini",
        provider="google",
        credentials={"api_key": "g-platform-secret"},
        connection_settings={},
    )
    setup = await db_session.create_named_model_configuration(
        admin_org.id,
        name="India voice",
        configuration={
            "version": 3,
            "mode": "pipeline",
            "llm": _sel(google),
            "stt": _sel(sarvam),
            "tts": _sel(sarvam),
        },
    )
    await db_session.set_default_named_model_configuration(admin_org.id, setup.uuid)
    own = await db_session.create_provider_connection(
        org.id,
        name="Customer's own",
        provider="sarvam",
        credentials={"api_key": "sk-customer"},
        connection_settings={},
    )

    async with _client(admin, superuser=True) as client:
        sources = (await client.get("/api/v1/yvos/admin/platform-keys/sources")).json()
        assert {s["uuid"] for s in sources} == {sarvam.uuid, google.uuid}
        assert "sk-platform-secret" not in str(sources)
        res = await client.post(
            f"/api/v1/yvos/admin/customers/{org.id}/platform-keys",
            json={"connection_uuids": [sarvam.uuid, google.uuid]},
        )
        assert res.status_code == 200, res.text
        assert res.json()["shared"] == 2
        assert res.json()["default_setup_uuid"]
        shared = (
            await client.get(f"/api/v1/yvos/admin/customers/{org.id}/platform-keys")
        ).json()["shared"]
    assert {s["name"] for s in shared} == {
        "Sarvam main (platform)",
        "Gemini (platform)",
    }
    copy_uuid = next(s for s in shared if s["source_connection_uuid"] == sarvam.uuid)[
        "connection_uuid"
    ]
    copy = await db_session.get_provider_connection(org.id, copy_uuid)
    assert copy.credentials == {"api_key": "sk-platform-secret"}

    # The customer's default model setup now runs on the platform's keys.
    default = await db_session.get_configuration(
        org.id, "MODEL_CONFIGURATION_DEFAULT_UUID"
    )
    assert default is not None
    named = await db_session.get_named_model_configuration(org.id, default.value)
    assert named.configuration["stt"]["provider_connection_uuid"] == copy_uuid

    base = "/api/v1/model-connections/provider-connections"
    async with _client(user) as client:
        listed = (await client.get(base)).json()
        assert "sk-platform-secret" not in str(listed)  # names only, never keys
        for method, path, body in (
            (
                "PATCH",
                f"{base}/{copy_uuid}",
                {"connection_settings": {"base_url": "https://evil.example"}},
            ),
            ("PATCH", f"{base}/{copy_uuid}/", {"name": "mine now"}),
            ("DELETE", f"{base}/{copy_uuid}", None),
            ("POST", f"{base}/{copy_uuid}/restore", None),
        ):
            res = await client.request(method, path, json=body)
            assert res.status_code == 403, (method, path, res.text)
            assert "provided by the platform" in res.json()["detail"]
        # The customer's own connection is not touched by the guard.
        res = await client.patch(f"{base}/{own.uuid}", json={"name": "Renamed"})
        assert res.status_code == 200, res.text
    copy = await db_session.get_provider_connection(org.id, copy_uuid)
    assert copy.connection_settings == {} and copy.name == "Sarvam main (platform)"

    # Rotating the key in the admin's workspace reaches the copy on the sweep.
    await db_session.update_provider_connection(
        admin_org.id, sarvam.uuid, changes={"credentials": {"api_key": "sk-rotated"}}
    )
    result = await billing.sweep()
    assert result["keys_synced"] >= 1
    copy = await db_session.get_provider_connection(org.id, copy_uuid)
    assert copy.credentials == {"api_key": "sk-rotated"}

    # Removing a key the customer's setup still uses is refused with a reason.
    with pytest.raises(platform_keys.PlatformKeyError):
        await platform_keys.unshare(org.id, sarvam.uuid)
    # Once their setup moves to their own key it can be removed.
    await db_session.update_named_model_configuration(
        org.id,
        named.uuid,
        changes={
            "configuration": {
                "version": 3,
                "mode": "pipeline",
                "llm": named.configuration["llm"],
                "stt": _sel(own),
                "tts": _sel(own),
            }
        },
    )
    async with _client(admin, superuser=True) as client:
        res = await client.delete(
            f"/api/v1/yvos/admin/customers/{org.id}/platform-keys/{sarvam.uuid}"
        )
        assert res.status_code == 200, res.text
    assert await db_session.get_provider_connection(org.id, copy_uuid) is None
    assert copy_uuid not in await yvos_db.platform_connection_uuids()


async def test_sharing_rules(db_session):
    admin, admin_org = await _make_user(db_session, "yv_keys_rules", superuser=True)
    _, org = await _make_user(db_session, "yv_keys_rules_cust")
    conn = await db_session.create_provider_connection(
        admin_org.id,
        name="Sarvam",
        provider="sarvam",
        credentials={"api_key": "k"},
        connection_settings={},
    )
    with pytest.raises(platform_keys.PlatformKeyError):
        await platform_keys.share(
            admin_org.id,
            admin_org.id,
            [conn.uuid],
            copy_default_setup=False,
            actor_user_id=1,
        )
    with pytest.raises(platform_keys.PlatformKeyError):
        await platform_keys.share(
            admin_org.id,
            org.id,
            ["not-a-uuid"],
            copy_default_setup=False,
            actor_user_id=1,
        )
    first = await platform_keys.share(
        admin_org.id, org.id, [conn.uuid], copy_default_setup=True, actor_user_id=1
    )
    again = await platform_keys.share(
        admin_org.id, org.id, [conn.uuid], copy_default_setup=False, actor_user_id=1
    )
    assert first["shared"] == 1 and again["shared"] == 0
    assert first["default_setup_uuid"] is None  # admin has no default setup
    copy_uuid = (await yvos_db.list_platform_connections(org.id))[0].connection_uuid
    with pytest.raises(platform_keys.PlatformKeyError):
        await platform_keys.share(
            org.id, admin_org.id, [copy_uuid], copy_default_setup=False, actor_user_id=1
        )


async def test_new_workspaces_get_wallet_and_platform_keys_automatically(
    db_session, monkeypatch
):
    """A customer who signs up after the switch-on runs on the platform's keys
    and voice setup, with a wallet on the default plan, with no admin step."""
    from datetime import UTC, datetime, timedelta

    _, admin_org = await _make_user(db_session, "yv_auto_admin", superuser=True)
    sarvam = await db_session.create_provider_connection(
        admin_org.id,
        name="Sarvam main",
        provider="sarvam",
        credentials={"api_key": "sk-auto-secret"},
        connection_settings={},
    )
    google = await db_session.create_provider_connection(
        admin_org.id,
        name="Gemini",
        provider="google",
        credentials={"api_key": "g-auto-secret"},
        connection_settings={},
    )
    # The admin's Dograh key is never given to customers (our keys only).
    await db_session.create_provider_connection(
        admin_org.id,
        name="Dograh",
        provider="dograh",
        credentials={"api_key": "dgr-auto-secret"},
        connection_settings={},
    )
    setup = await db_session.create_named_model_configuration(
        admin_org.id,
        name="Voice",
        configuration={
            "version": 3,
            "mode": "pipeline",
            "llm": {**_sel(google), "model": "gemini-2.5-flash"},
            "stt": _sel(sarvam),
            "tts": _sel(sarvam),
        },
    )
    await db_session.set_default_named_model_configuration(
        admin_org.id, setup.uuid, expected_revision=setup.revision
    )
    await yvos_db.save_plan(
        None,
        name="Auto plan",
        price_per_minute_paise=300,
        billing_increment_seconds=1,
        is_default=True,
        is_active=True,
    )

    # Off by default: nothing happens without both settings.
    since = (datetime.now(UTC) - timedelta(seconds=5)).isoformat()
    monkeypatch.setenv("YVOS_BILLING_AUTO_SINCE", since)
    monkeypatch.setenv("YVOS_PLATFORM_KEYS_ORG_ID", str(admin_org.id))
    _, org = await _make_user(db_session, "yv_auto_cust")
    assert await platform_keys.auto_share_new_workspaces() == 0

    monkeypatch.setenv("YVOS_BILLING_AUTO_ENABLE", "true")
    result = await billing.sweep()
    assert result["keys_shared"] >= 1
    account = await yvos_db.get_billing_account(org.id)
    assert account is not None and account.platform_pays_providers
    shared = await platform_keys.list_shared(org.id)
    assert sorted(s["name"] for s in shared) == [
        "Gemini (platform)",
        "Sarvam main (platform)",
    ]
    default = await db_session.get_configuration(
        org.id, "MODEL_CONFIGURATION_DEFAULT_UUID"
    )
    named = await db_session.get_named_model_configuration(org.id, default.value)
    assert named.name == platform_keys.DEFAULT_SETUP_NAME
    copies = {s["source_connection_uuid"]: s["connection_uuid"] for s in shared}
    assert named.configuration["tts"]["provider_connection_uuid"] == copies[sarvam.uuid]
    # A named customer setup is used instead of the admin's own default.
    custom = await db_session.create_named_model_configuration(
        admin_org.id,
        name="Customer voice",
        configuration={
            "version": 3,
            "mode": "pipeline",
            "llm": {**_sel(google), "model": "gemini-2.5-flash-lite"},
            "stt": _sel(sarvam),
            "tts": _sel(sarvam),
        },
    )
    monkeypatch.setenv("YVOS_PLATFORM_CUSTOMER_SETUP_UUID", custom.uuid)
    _, org2 = await _make_user(db_session, "yv_auto_cust2")
    await billing.sweep()
    default2 = await db_session.get_configuration(
        org2.id, "MODEL_CONFIGURATION_DEFAULT_UUID"
    )
    named2 = await db_session.get_named_model_configuration(org2.id, default2.value)
    assert named2.configuration["llm"]["model"] == "gemini-2.5-flash-lite"
    # The admin's own workspace is never set up as a customer, and a second
    # sweep shares nothing again.
    assert await platform_keys.list_shared(admin_org.id) == []
    assert await platform_keys.auto_share_new_workspaces() == 0
