"""YourVoiceOS SaaS add-ons (fork): wallet billing, invoices, admin panel,
single-call deletion, suspension and API key limits."""

from __future__ import annotations

import hashlib
import hmac
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from api.db.yvos_client import yvos_db
from api.enums import OrganizationConfigurationKey
from api.services.authz.permissions import Perm, permissions_for_role
from api.services.call_concurrency import call_concurrency
from api.services.yvos import api_key_scopes, billing

LIMIT_KEY = OrganizationConfigurationKey.CONCURRENT_CALL_LIMIT.value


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
    from api.app import app
    from api.services.auth.depends import get_superuser, get_user

    async def as_user():
        return user

    async def as_superuser():
        if not superuser:
            from fastapi import HTTPException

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


async def _completed_run(db_session, user, org, seconds: float, mode: str = "vobiz"):
    wf = await db_session.create_workflow(
        f"wf-{seconds}-{mode}", {"nodes": [], "edges": []}, user.id, org.id
    )
    run = await db_session.create_workflow_run(
        "run", wf.id, mode, user.id, organization_id=org.id
    )
    await db_session.update_workflow_run(
        run.id,
        is_completed=True,
        usage_info={"call_duration_seconds": seconds},
        state="completed",
    )
    return wf, run


async def _plan(price_paise=600, increment=1, default=True, name="Starter"):
    return await yvos_db.save_plan(
        None,
        name=name,
        price_per_minute_paise=price_paise,
        billing_increment_seconds=increment,
        is_default=default,
        is_active=True,
    )


# ---------------------------------------------------------------------- #
# money
# ---------------------------------------------------------------------- #
def test_charge_is_rounded_up_per_second_and_per_minute():
    per_second = SimpleNamespace(
        price_per_minute_paise=600, billing_increment_seconds=1
    )
    per_minute = SimpleNamespace(
        price_per_minute_paise=600, billing_increment_seconds=60
    )
    assert billing.compute_charge(90, per_second) == (90, 900)
    assert billing.compute_charge(90.2, per_second) == (91, 910)
    assert billing.compute_charge(61, per_minute) == (120, 1200)
    assert billing.compute_charge(None, per_second) == (0, 0)
    assert billing.compute_charge(0, per_minute) == (0, 0)


def test_gst_split_inside_and_outside_the_sellers_state(monkeypatch):
    monkeypatch.setenv("YVOS_SELLER_STATE_CODE", "24")
    assert billing.split_gst(10000, "24") == {
        "cgst_paise": 900,
        "sgst_paise": 900,
        "igst_paise": 0,
        "gst_paise": 1800,
    }
    assert billing.split_gst(10000, "27") == {
        "cgst_paise": 0,
        "sgst_paise": 0,
        "igst_paise": 1800,
        "gst_paise": 1800,
    }


def test_financial_year_label():
    from datetime import datetime

    assert billing.financial_year(datetime(2026, 12, 16)) == "2026-27"
    assert billing.financial_year(datetime(2027, 3, 31)) == "2026-27"
    assert billing.financial_year(datetime(2027, 4, 1)) == "2027-28"


# ---------------------------------------------------------------------- #
# wallet, charging, pause and resume
# ---------------------------------------------------------------------- #
async def test_calls_are_charged_once_and_an_empty_wallet_pauses_calls(db_session):
    user, org = await _make_user(db_session, "yv_bill")
    await _plan()
    await billing.enable_billing(org.id, opening_credit_paise=100)
    _, run = await _completed_run(db_session, user, org, 90)

    result = await billing.sweep()
    assert result["calls_charged"] >= 1
    account = await yvos_db.get_billing_account(org.id)
    assert account.balance_paise == 100 - 900
    assert account.paused is True
    assert await call_concurrency.get_org_concurrent_limit(org.id) == 0

    # Charging is idempotent.
    await billing.sweep()
    assert (await yvos_db.get_billing_account(org.id)).balance_paise == -800
    rows, total = await yvos_db.list_ledger(org.id)
    assert [r.kind for r in rows].count("call") == 1
    assert rows[0].workflow_run_id == run.id and rows[0].billed_seconds == 90

    # Top-up by admin adjustment resumes and restores the default limit.
    await billing.adjust_balance(org.id, 5000, "test credit", user.id)
    account = await yvos_db.get_billing_account(org.id)
    assert account.paused is False and account.balance_paise == 4200
    assert await db_session.get_configuration(org.id, LIMIT_KEY) is None
    assert await call_concurrency.get_org_concurrent_limit(org.id) == (
        call_concurrency.default_concurrent_limit
    )


async def test_a_custom_call_limit_is_restored_after_a_pause(db_session):
    user, org = await _make_user(db_session, "yv_limit")
    await db_session.upsert_configuration(org.id, LIMIT_KEY, {"value": 3})
    await _plan()
    await billing.enable_billing(org.id, opening_credit_paise=0)
    assert await call_concurrency.get_org_concurrent_limit(org.id) == 0
    await billing.adjust_balance(org.id, 1000, "credit", user.id)
    assert await call_concurrency.get_org_concurrent_limit(org.id) == 3


async def test_workspaces_without_a_wallet_and_text_chats_are_never_charged(db_session):
    user, org = await _make_user(db_session, "yv_free")
    await _plan()
    await _completed_run(db_session, user, org, 120)
    billed_user, billed_org = await _make_user(db_session, "yv_chat")
    await billing.enable_billing(billed_org.id, opening_credit_paise=1000)
    await _completed_run(db_session, billed_user, billed_org, 60, mode="textchat")

    await billing.sweep()
    assert await yvos_db.get_billing_account(org.id) is None
    assert await db_session.get_configuration(org.id, LIMIT_KEY) is None
    assert (await yvos_db.get_billing_account(billed_org.id)).balance_paise == 1000


async def test_calls_before_billing_started_are_not_charged(db_session):
    user, org = await _make_user(db_session, "yv_before")
    await _completed_run(db_session, user, org, 300)
    await _plan()
    await billing.enable_billing(org.id, opening_credit_paise=500)
    await billing.sweep()
    assert (await yvos_db.get_billing_account(org.id)).balance_paise == 500


# ---------------------------------------------------------------------- #
# Razorpay top-up and GST invoice
# ---------------------------------------------------------------------- #
@pytest.fixture
def razorpay_env(monkeypatch):
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_x")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "secret_x")
    monkeypatch.setenv("RAZORPAY_WEBHOOK_SECRET", "whsec_x")
    monkeypatch.setenv("YVOS_SELLER_STATE_CODE", "24")
    monkeypatch.setenv("YVOS_SELLER_GSTIN", "24ABCDE1234F1Z5")
    counter = {"n": 0}

    async def fake_order(total, receipt, notes):
        counter["n"] += 1
        return {"id": f"order_test_{receipt}_{counter['n']}", "amount": total}

    monkeypatch.setattr(billing, "_razorpay_create_order", fake_order)


async def test_topup_credits_wallet_and_issues_one_gst_invoice(
    db_session, razorpay_env
):
    user, org = await _make_user(db_session, "yv_topup")
    await _plan()
    await billing.enable_billing(org.id, opening_credit_paise=0)
    async with _client(user) as client:
        r = await client.put(
            "/api/v1/yvos/billing/profile",
            json={"billing_name": "Acme Pvt Ltd", "gstin": "27abcde1234f1z5"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["state_code"] == "27"

        r = await client.post(
            "/api/v1/yvos/billing/topup", json={"amount_paise": 100000}
        )
        assert r.status_code == 200, r.text
        order = r.json()
        assert order["gst_paise"] == 18000 and order["total_paise"] == 118000

        oid = order["razorpay_order_id"]
        sig = hmac.new(b"secret_x", f"{oid}|pay_1".encode(), hashlib.sha256).hexdigest()
        bad = await client.post(
            "/api/v1/yvos/billing/topup/confirm",
            json={
                "razorpay_order_id": oid,
                "razorpay_payment_id": "pay_1",
                "razorpay_signature": "nope",
            },
        )
        assert bad.status_code == 400

        r = await client.post(
            "/api/v1/yvos/billing/topup/confirm",
            json={
                "razorpay_order_id": oid,
                "razorpay_payment_id": "pay_1",
                "razorpay_signature": sig,
            },
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["balance_paise"] == 100000
        inv = body["invoice"]
        assert inv["igst_paise"] == 18000 and inv["cgst_paise"] == 0
        assert inv["number"].startswith("YV/") and inv["number"].endswith("/00001")

        # The same payment arriving again by webhook changes nothing.
        event = {
            "event": "payment.captured",
            "payload": {"payment": {"entity": {"id": "pay_1", "order_id": oid}}},
        }
        raw = json.dumps(event).encode()
        wsig = hmac.new(b"whsec_x", raw, hashlib.sha256).hexdigest()
        r = await client.post(
            "/api/v1/public/yvos/razorpay/webhook",
            content=raw,
            headers={"X-Razorpay-Signature": wsig, "Content-Type": "application/json"},
        )
        assert r.status_code == 200 and r.json()["status"] == "settled"
        r = await client.post(
            "/api/v1/public/yvos/razorpay/webhook",
            content=raw,
            headers={"X-Razorpay-Signature": "bad"},
        )
        assert r.status_code == 400

        assert (await yvos_db.get_billing_account(org.id)).balance_paise == 100000
        invoices = (await client.get("/api/v1/yvos/billing/invoices")).json()
        assert len(invoices) == 1
        html = await client.get(f"/api/v1/yvos/billing/invoices/{invoices[0]['id']}")
        assert html.status_code == 200 and "Acme Pvt Ltd" in html.text
        assert "IGST" in html.text


async def test_webhook_alone_settles_an_order(db_session, razorpay_env):
    user, org = await _make_user(db_session, "yv_hook")
    await _plan()
    await billing.enable_billing(org.id, opening_credit_paise=0)
    order = await billing.create_topup_order(org.id, 50000, user.id)
    oid = order["razorpay_order_id"]
    event = {
        "event": "order.paid",
        "payload": {"payment": {"entity": {"id": "pay_w", "order_id": oid}}},
    }
    raw = json.dumps(event).encode()
    sig = hmac.new(b"whsec_x", raw, hashlib.sha256).hexdigest()
    assert await billing.handle_webhook(raw, sig, event) == "settled"
    account = await yvos_db.get_billing_account(org.id)
    assert account.balance_paise == 50000 and account.paused is False


async def test_topup_below_minimum_is_refused(db_session, razorpay_env):
    user, org = await _make_user(db_session, "yv_min")
    await _plan()
    await billing.enable_billing(org.id, opening_credit_paise=0)
    with pytest.raises(billing.BillingError):
        await billing.create_topup_order(org.id, 100, user.id)


async def test_another_workspace_cannot_confirm_my_order(db_session, razorpay_env):
    user, org = await _make_user(db_session, "yv_mine")
    other, other_org = await _make_user(db_session, "yv_theirs")
    await _plan()
    await billing.enable_billing(org.id, opening_credit_paise=0)
    order = await billing.create_topup_order(org.id, 50000, user.id)
    oid = order["razorpay_order_id"]
    sig = hmac.new(b"secret_x", f"{oid}|pay_x".encode(), hashlib.sha256).hexdigest()
    async with _client(other) as client:
        r = await client.post(
            "/api/v1/yvos/billing/topup/confirm",
            json={
                "razorpay_order_id": oid,
                "razorpay_payment_id": "pay_x",
                "razorpay_signature": sig,
            },
        )
    assert r.status_code == 400


async def test_billing_account_says_disabled_when_off(db_session):
    user, _ = await _make_user(db_session, "yv_off")
    async with _client(user) as client:
        r = await client.get("/api/v1/yvos/billing/account")
    assert r.status_code == 200 and r.json()["enabled"] is False


# ---------------------------------------------------------------------- #
# admin
# ---------------------------------------------------------------------- #
async def test_admin_routes_need_a_superuser(db_session):
    user, _ = await _make_user(db_session, "yv_notadmin")
    async with _client(user, superuser=False) as client:
        r = await client.get("/api/v1/yvos/admin/customers")
    assert r.status_code == 403


async def test_admin_can_manage_plans_and_customers(db_session):
    admin, admin_org = await _make_user(db_session, "yv_admin", superuser=True)
    cust, cust_org = await _make_user(db_session, "yv_cust")
    async with _client(admin, superuser=True) as client:
        r = await client.post(
            "/api/v1/yvos/admin/plans",
            json={"name": "Growth", "price_per_minute_paise": 500, "is_default": True},
        )
        assert r.status_code == 200, r.text
        plan_id = r.json()["id"]
        r = await client.post(
            f"/api/v1/yvos/admin/customers/{cust_org.id}/billing",
            json={"plan_id": plan_id, "opening_credit_paise": 2000},
        )
        assert r.status_code == 200 and r.json()["balance_paise"] == 2000
        r = await client.post(
            f"/api/v1/yvos/admin/customers/{cust_org.id}/adjust",
            json={"amount_paise": -500, "note": "refund correction"},
        )
        assert r.json()["balance_paise"] == 1500
        customers = (await client.get("/api/v1/yvos/admin/customers")).json()
        row = next(c for c in customers if c["organization_id"] == cust_org.id)
        assert row["billing_enabled"] and row["plan_name"] == "Growth"
        assert row["balance_paise"] == 1500
        assert row["owner_email"] is None or isinstance(row["owner_email"], str)


# ---------------------------------------------------------------------- #
# API key limits
# ---------------------------------------------------------------------- #
def test_only_workspace_level_actions_can_be_given_to_a_key():
    assert api_key_scopes.normalize(
        ["calls.create", "workflows.read", "calls.create"]
    ) == [
        "workflows.read",
        "calls.create",
    ]
    with pytest.raises(ValueError):
        api_key_scopes.normalize(["members.manage"])


async def test_a_limited_key_keeps_only_its_actions(db_session):
    user, org = await _make_user(db_session, "yv_scope")
    key, _raw = await db_session.create_api_key(org.id, "n8n", user.id)
    owner = permissions_for_role("owner")
    holder = SimpleNamespace()
    assert await api_key_scopes.restrict_permissions(holder, owner) == owner

    setattr(holder, api_key_scopes.API_KEY_ID_ATTR, key.id)
    assert await api_key_scopes.restrict_permissions(holder, owner) == owner

    async with _client(user) as client:
        r = await client.put(
            f"/api/v1/yvos/api-keys/{key.id}/scope",
            json={"permissions": ["calls.create"]},
        )
        assert r.status_code == 200, r.text
        assert r.json()["scopes"][str(key.id)] == ["calls.create"]
        bad = await client.put(
            f"/api/v1/yvos/api-keys/{key.id}/scope",
            json={"permissions": ["org.manage"]},
        )
        assert bad.status_code == 400
    assert await api_key_scopes.restrict_permissions(holder, owner) == frozenset(
        {Perm.CALLS_CREATE}
    )
    assert await api_key_scopes.key_allows(key.id, Perm.CALLS_CREATE)
    assert not await api_key_scopes.key_allows(key.id, Perm.WORKFLOWS_WRITE)

    async with _client(user) as client:
        r = await client.put(
            f"/api/v1/yvos/api-keys/{key.id}/scope", json={"permissions": None}
        )
    assert r.json()["scopes"] == {}


async def test_keys_of_another_workspace_cannot_be_limited(db_session):
    user, org = await _make_user(db_session, "yv_scope_a")
    other, other_org = await _make_user(db_session, "yv_scope_b")
    key, _ = await db_session.create_api_key(other_org.id, "theirs", other.id)
    async with _client(user) as client:
        r = await client.put(
            f"/api/v1/yvos/api-keys/{key.id}/scope",
            json={"permissions": ["calls.read"]},
        )
    assert r.status_code == 404


# ---------------------------------------------------------------------- #
# data deletion
# ---------------------------------------------------------------------- #
async def test_delete_one_call_removes_it_and_logs_the_deletion(db_session):
    user, org = await _make_user(db_session, "yv_del")
    other, other_org = await _make_user(db_session, "yv_del_other")
    _, run = await _completed_run(db_session, user, org, 30)
    _, their_run = await _completed_run(db_session, other, other_org, 30)
    async with _client(user) as client:
        r = await client.delete(f"/api/v1/yvos/calls/{their_run.id}")
        assert r.status_code == 404
        r = await client.delete(f"/api/v1/yvos/calls/{run.id}")
        assert r.status_code == 200, r.text
        r = await client.delete(f"/api/v1/yvos/calls/{run.id}")
        assert r.status_code == 404
    log = await yvos_db.list_deletion_log(org.id)
    assert log[0].kind == "call" and log[0].target == str(run.id)
    assert await db_session.get_workflow_run_by_id(run.id) is None
    assert await db_session.get_workflow_run_by_id(their_run.id) is not None


def test_run_storage_keys_cover_recordings_and_transcripts():
    from api.services.yvos.data_deletion import run_storage_keys

    keys = run_storage_keys(
        {
            "id": 7,
            "recording_url": "recordings/7.wav",
            "transcript_url": "transcripts/7.txt",
            "storage_backend": "minio",
            "extra": {
                "recordings": {
                    "user": {
                        "storage_key": "recordings/7/user.wav",
                        "storage_backend": "s3",
                    }
                }
            },
        }
    )
    assert ("minio", "recordings/7.wav") in keys
    assert ("s3", "recordings/7/user.wav") in keys
    assert ("minio", "transcripts/7.txt") in keys


async def test_a_limited_key_is_refused_on_real_routes(db_session, monkeypatch):
    """End to end through Dograh's own API-key login (the approved hook)."""
    from api.app import app

    async def owner(user_id, organization_id):
        return "owner"

    monkeypatch.setattr(db_session, "get_membership_role", owner)

    user, org = await _make_user(db_session, "yv_scope_e2e")
    key, raw = await db_session.create_api_key(org.id, "n8n", user.id)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        r = await c.get("/api/v1/workflow/count", headers={"X-API-Key": raw})
        assert r.status_code == 200, r.text
        await yvos_db.set_api_key_scope(key.id, ["calls.create"])
        r = await c.get("/api/v1/workflow/count", headers={"X-API-Key": raw})
        assert r.status_code == 403
        await yvos_db.set_api_key_scope(key.id, ["workflows.read", "calls.create"])
        r = await c.get("/api/v1/workflow/count", headers={"X-API-Key": raw})
        assert r.status_code == 200
        await yvos_db.set_api_key_scope(key.id, None)
        r = await c.get("/api/v1/workflow/count", headers={"X-API-Key": raw})
        assert r.status_code == 200


# ---------------------------------------------------------------------- #
# platform admin panel: overview, users, workspace detail, suspension
# ---------------------------------------------------------------------- #
async def test_admin_panel_routes_need_a_superuser(db_session):
    user, org = await _make_user(db_session, "yv_panel_noadmin")
    async with _client(user, superuser=False) as client:
        for path in (
            "/api/v1/yvos/admin/overview",
            "/api/v1/yvos/admin/users",
            f"/api/v1/yvos/admin/customers/{org.id}",
            "/api/v1/yvos/admin/system",
        ):
            assert (await client.get(path)).status_code == 403, path
        r = await client.post(
            f"/api/v1/yvos/admin/customers/{org.id}/suspend", json={"reason": "x"}
        )
        assert r.status_code == 403
        r = await client.put(
            f"/api/v1/yvos/admin/customers/{org.id}/white-label",
            json={"enabled": True},
        )
        assert r.status_code == 403


async def test_admin_overview_users_detail_and_system(db_session):
    admin, _ = await _make_user(db_session, "yv_panel_admin", superuser=True)
    user, org = await _make_user(db_session, "yv_panel_cust")
    await db_session.add_user_to_organization(user.id, org.id, role="owner")
    await _completed_run(db_session, user, org, 90)
    await _completed_run(db_session, user, org, 30, mode="textchat")
    async with _client(admin, superuser=True) as client:
        r = await client.get("/api/v1/yvos/admin/overview")
        assert r.status_code == 200, r.text
        o = r.json()
        assert o["workspaces"] >= 2 and o["users"] >= 2
        # Text chats are not calls.
        assert o["calls_today"]["calls"] >= 1
        assert o["calls_month"]["seconds"] >= 90
        assert len(o["daily"]) == 30 and o["daily"][-1]["calls"] >= 1

        r = await client.get("/api/v1/yvos/admin/users", params={"limit": 200})
        assert r.status_code == 200
        ids = {u["id"]: u for u in r.json()["users"]}
        assert user.id in ids
        assert any(w["organization_id"] == org.id for w in ids[user.id]["workspaces"])

        r = await client.get(f"/api/v1/yvos/admin/customers/{org.id}")
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["agents"] == 2 and d["calls_total"] == 2
        assert d["billing"]["enabled"] is False and d["suspended"] is False
        assert {c["seconds"] for c in d["recent_calls"]} == {90, 30}

        assert (
            await client.get("/api/v1/yvos/admin/customers/999999")
        ).status_code == 404

        r = await client.get("/api/v1/yvos/admin/system")
        assert r.status_code == 200
        assert any(c["name"] == "Database" and c["ok"] for c in r.json()["checks"])


async def _limit(db_session, org_id):
    row = await db_session.get_configuration(
        org_id, OrganizationConfigurationKey.CONCURRENT_CALL_LIMIT.value
    )
    return None if row is None else row.value


async def test_suspend_blocks_calls_and_restores_the_custom_limit(db_session):
    admin, _ = await _make_user(db_session, "yv_susp_admin", superuser=True)
    _, org = await _make_user(db_session, "yv_susp_cust")
    key = OrganizationConfigurationKey.CONCURRENT_CALL_LIMIT.value
    await db_session.upsert_configuration(org.id, key, {"value": 7})
    async with _client(admin, superuser=True) as client:
        r = await client.post(
            f"/api/v1/yvos/admin/customers/{org.id}/suspend",
            json={"reason": "Unpaid invoice"},
        )
        assert r.status_code == 200, r.text
        assert (
            r.json()["suspended"] and r.json()["suspended_reason"] == "Unpaid invoice"
        )
        assert await _limit(db_session, org.id) == {"value": 0}
        customers = (await client.get("/api/v1/yvos/admin/customers")).json()
        assert next(c for c in customers if c["organization_id"] == org.id)["suspended"]

        r = await client.post(f"/api/v1/yvos/admin/customers/{org.id}/unsuspend")
        assert r.status_code == 200 and r.json()["suspended"] is False
    assert await _limit(db_session, org.id) == {"value": 7}


async def test_wallet_pause_and_suspension_never_lift_each_other(db_session):
    _, org = await _make_user(db_session, "yv_susp_wallet")
    await _plan()
    await billing.enable_billing(org.id, opening_credit_paise=100)
    from api.services.yvos import suspension

    # Suspend first, then the wallet empties: still blocked after unsuspend.
    await suspension.suspend(org.id, "check", None)
    await billing.adjust_balance(org.id, -200, "empty it", None)
    assert (await yvos_db.get_billing_account(org.id)).paused
    await suspension.unsuspend(org.id)
    assert await _limit(db_session, org.id) == {"value": 0}
    # Top-up lifts the last hold: back to "no limit set".
    await billing.adjust_balance(org.id, 500, "top up", None)
    assert await _limit(db_session, org.id) is None

    # Wallet empty first, then suspended: a top-up keeps calls blocked.
    await billing.adjust_balance(org.id, -1000, "empty again", None)
    await suspension.suspend(org.id, "check 2", None)
    await billing.adjust_balance(org.id, 2000, "top up", None)
    assert not (await yvos_db.get_billing_account(org.id)).paused
    assert await _limit(db_session, org.id) == {"value": 0}
    await suspension.unsuspend(org.id)
    assert await _limit(db_session, org.id) is None


# ---------------------------------------------------------------------- #
# white-label (only when a platform admin turned it on)
# ---------------------------------------------------------------------- #
async def test_branding_is_locked_until_the_admin_turns_white_label_on(db_session):
    admin, _ = await _make_user(db_session, "yv_wl_admin", superuser=True)
    user, org = await _make_user(db_session, "yv_wl_cust")
    brand = {
        "brand_name": "Acme Voice",
        "primary_color": "#1A73E8",
        "support_email": "help@acme.in",
        "custom_domain": "https://App.Acme.in/",
    }
    async with _client(user) as client:
        got = (await client.get("/api/v1/yvos/branding")).json()
        assert got["white_label_enabled"] is False
        r = await client.put("/api/v1/yvos/branding", json=brand)
        assert r.status_code == 403
        r = await client.put(
            "/api/v1/yvos/branding",
            json=brand,
            headers={"X-API-Key": "dgr_whatever"},
        )
        assert r.status_code in (401, 403)

    async with _client(admin, superuser=True) as client:
        r = await client.put(
            f"/api/v1/yvos/admin/customers/{org.id}/white-label",
            json={"enabled": True},
        )
        assert r.status_code == 200, r.text
        assert r.json()["branding"]["white_label_enabled"] is True
        rows = (await client.get("/api/v1/yvos/admin/customers")).json()
        assert next(c for c in rows if c["organization_id"] == org.id)["white_label"]
        missing = await client.put(
            "/api/v1/yvos/admin/customers/999999999/white-label",
            json={"enabled": True},
        )
        assert missing.status_code == 404

    async with _client(user) as client:
        r = await client.put("/api/v1/yvos/branding", json=brand)
        assert r.status_code == 200, r.text
        assert r.json()["custom_domain"] == "app.acme.in"
        assert r.json()["white_label_enabled"] is True
        bad = await client.put("/api/v1/yvos/branding", json={"primary_color": "blue"})
        assert bad.status_code == 400
        pub = (
            await client.get("/api/v1/public/yvos/branding?host=app.acme.in:443")
        ).json()
        assert pub["brand_name"] == "Acme Voice" and pub.get("support_email") is None
        assert pub["white_label_enabled"] is False  # never exposed publicly
        none = (
            await client.get("/api/v1/public/yvos/branding?host=other.example.com")
        ).json()
        assert none["brand_name"] is None

    # Turning it off hides the brand everywhere but keeps what was saved.
    async with _client(admin, superuser=True) as client:
        r = await client.put(
            f"/api/v1/yvos/admin/customers/{org.id}/white-label",
            json={"enabled": False},
        )
        assert r.status_code == 200
    async with _client(user) as client:
        pub = (await client.get("/api/v1/public/yvos/branding?host=app.acme.in")).json()
        assert pub["brand_name"] is None
        got = (await client.get("/api/v1/yvos/branding")).json()
        assert got["white_label_enabled"] is False and got["brand_name"] == "Acme Voice"
        assert (
            await client.put("/api/v1/yvos/branding", json=brand)
        ).status_code == 403


async def test_a_domain_can_belong_to_only_one_workspace(db_session):
    one, org1 = await _make_user(db_session, "yv_wl_one")
    two, org2 = await _make_user(db_session, "yv_wl_two")
    from api.services.yvos import branding

    await branding.set_enabled(org1.id, True)
    await branding.set_enabled(org2.id, True)
    async with _client(one) as client:
        r = await client.put(
            "/api/v1/yvos/branding", json={"custom_domain": "voice.one.in"}
        )
        assert r.status_code == 200
    async with _client(two) as client:
        r = await client.put(
            "/api/v1/yvos/branding", json={"custom_domain": "voice.one.in"}
        )
    assert r.status_code == 400
