"""A customer's own price and call limit, and the admin CSV downloads
(YourVoiceOS fork, add-only)."""

from __future__ import annotations

import csv
import io

import pytest

from api.db.yvos_client import yvos_db
from api.services.call_concurrency.service import CallConcurrencyService
from api.services.yvos import balance_alerts, billing, call_limits, suspension
from api.tests.test_yvos_audit import (  # noqa: F401 - fixture
    API,
    _client,
    _log,
    _person,
    no_bootstrap,
)

ADMIN = f"{API}/yvos/admin"

pytestmark = pytest.mark.usefixtures("no_bootstrap")


async def _limit(org):
    return await CallConcurrencyService().get_org_concurrent_limit(org.id)


async def _wallet(org, balance=10_000, price=600):
    plan = await yvos_db.save_plan(
        None,
        name=f"Plan {org.id}",
        price_per_minute_paise=price,
        billing_increment_seconds=1,
    )
    await billing.enable_billing(org.id, plan.id, balance)
    return plan


def _run(org, run_id):
    return {
        "organization_id": org.id,
        "workflow_run_id": run_id,
        "usage_info": {"call_duration_seconds": 60},
        "mode": "vobiz",
    }


async def _terms(client, org, price=None, limit=None):
    return await client.put(
        f"{ADMIN}/customers/{org.id}/terms",
        json={"own_price_paise": price, "call_limit": limit},
    )


async def test_only_platform_admins_and_only_sensible_values(db_session):
    admin, _ = await _person(db_session, "tm_admin", superuser=True)
    customer, org = await _person(db_session, "tm_customer")
    async with _client(customer) as client:
        assert (await _terms(client, org, limit=500)).status_code == 403
        assert (await client.get(f"{ADMIN}/calls.csv")).status_code == 403
        assert (await client.get(f"{ADMIN}/customers.csv")).status_code == 403
    async with _client(admin) as client:
        assert (await _terms(client, org, limit=0)).status_code == 422
        assert (await _terms(client, org, price=-1)).status_code == 422
        r = await client.put(f"{ADMIN}/customers/{org.id}/terms", json={})
        assert r.status_code == 422  # never clears something by accident
        r = await client.put(
            f"{ADMIN}/customers/999999999/terms",
            json={"own_price_paise": None, "call_limit": 5},
        )
        assert r.status_code == 404
        # No wallet: a price would do nothing, a limit works.
        r = await _terms(client, org, price=100, limit=5)
        assert r.status_code == 409
        assert await call_limits.get(org.id) is None
        assert (await _terms(client, org, limit=5)).json()["call_limit"] == 5
    assert await _limit(org) == 5


async def test_own_price_is_charged_only_to_that_customer(db_session):
    admin, _ = await _person(db_session, "tp_admin", superuser=True)
    _, org = await _person(db_session, "tp_one")
    _, other = await _person(db_session, "tp_two")
    plan = await _wallet(org)
    await billing.enable_billing(other.id, plan.id, 10_000)
    async with _client(admin) as client:
        r = await _terms(client, org, price=350)
        assert r.status_code == 200, r.text
        assert r.json()["own_price_paise"] == 350
        assert r.json()["billing"]["plan"]["price_per_minute_paise"] == 350
        listed = {
            c["organization_id"]: c
            for c in (await client.get(f"{ADMIN}/customers")).json()
        }
        assert listed[org.id]["own_price_paise"] == 350
        assert listed[other.id]["own_price_paise"] is None

    plans, accounts = {}, {}  # shared, as in the sweep
    for number, one in enumerate((org, other), start=910_001):
        assert await billing.charge_run(_run(one, number), plans, None, accounts)
    assert (await yvos_db.get_billing_account(org.id)).balance_paise == 9_650
    assert (await yvos_db.get_billing_account(other.id)).balance_paise == 9_400
    assert await balance_alerts._minutes_left(org.id, 9_650) == 27

    async with _client(admin) as client:
        r = await _terms(client, org)
        assert r.json()["billing"]["plan"]["price_per_minute_paise"] == 600
        assert (await _terms(client, org, price=0)).json()["own_price_paise"] == 0
    await billing.charge_run(_run(org, 910_003), {}, None, {})
    assert (await yvos_db.get_billing_account(org.id)).balance_paise == 9_650


async def test_a_new_limit_never_unblocks_calls(db_session):
    _, org = await _person(db_session, "tl_one")
    await _wallet(org, balance=0)
    assert await _limit(org) == 0
    await call_limits.set_limit(org.id, 25)
    assert await _limit(org) == 0 and await call_limits.get(org.id) == 25
    # Suspended on top, then topped up: the suspension keeps the new value.
    await suspension.suspend(org.id, "check", None)
    await call_limits.set_limit(org.id, 30)
    await billing.adjust_balance(org.id, 5_000, "top-up", None)
    assert await _limit(org) == 0 and await call_limits.get(org.id) == 30
    await call_limits.set_limit(org.id, 35)
    assert await _limit(org) == 0
    await suspension.unsuspend(org.id)
    assert await _limit(org) == 35 == await call_limits.get(org.id)
    await call_limits.set_limit(org.id, None)
    assert await _limit(org) == call_limits.DEFAULT
    # Suspended first, the wallet runs empty after.
    await suspension.suspend(org.id, "check", None)
    await billing.adjust_balance(org.id, -5_000, "used", None)
    await call_limits.set_limit(org.id, 40)
    assert await _limit(org) == 0 and await call_limits.get(org.id) == 40
    await suspension.unsuspend(org.id)
    assert await _limit(org) == 0 and await call_limits.get(org.id) == 40
    await billing.adjust_balance(org.id, 5_000, "top-up", None)
    assert await _limit(org) == 40


async def test_the_change_is_in_the_activity_log(db_session):
    admin, _ = await _person(db_session, "ta_admin", superuser=True)
    _, org = await _person(db_session, "ta_one")
    await _wallet(org)
    async with _client(admin) as client:
        await _terms(client, org, price=350, limit=25)
    row = next(r for r in await _log(org) if r.module == "billing")
    assert row.action == "updated"
    changes = {c["field"]: (c.get("before"), c.get("after")) for c in row.changes}
    assert changes["Own price per minute"] == (None, "₹3.50")
    assert changes["Calls at once"] == (None, "25")


async def test_customers_csv(db_session):
    admin, home = await _person(db_session, "tc_admin", superuser=True)
    _, org = await _person(db_session, "tc_one")
    await _wallet(org)
    await yvos_db.update_billing_account(org.id, own_price_paise=350)
    async with _client(admin) as client:
        r = await client.get(
            f"{ADMIN}/customers.csv", params={"timezone": "Asia/Calcutta"}
        )
        assert (
            r.status_code == 200 and "customers.csv" in r.headers["content-disposition"]
        )
        rows = list(csv.DictReader(io.StringIO(r.text.removeprefix("\ufeff"))))
        row = next(x for x in rows if x["ID"] == str(org.id))
        assert row["Owner"] == "tc_one@example.com" and row["Status"] == "Active"
        assert row["Own price per minute (INR)"] == "3.50"
        assert row["Balance (INR)"] == "100.00"
        await yvos_db.update_billing_account(org.id, balance_paise=-1250)
        r = await client.get(f"{ADMIN}/customers.csv")
        row = next(x for x in r.text.splitlines() if x.startswith(f"{org.id},"))
        assert ",-12.50," in row  # a number, not text
        r = await client.get(f"{ADMIN}/calls.csv", params={"timezone": "Mars/Base"})
        assert r.status_code == 400
        r = await client.get(f"{ADMIN}/calls.csv", params={"organization_id": org.id})
        assert r.status_code == 200 and len(r.text.splitlines()) == 1
    assert [x.action for x in await _log(home)].count("exported") == 3
