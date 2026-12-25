"""YourVoiceOS launch add-ons (fork, add-only): balance emails, sign-in
limits, simulated callers and the public page settings."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException, Request
from httpx import ASGITransport, AsyncClient

from api.db.yvos_client import yvos_db
from api.services.yvos import auth_limits, balance_alerts, billing, emails, simulator


async def _make_user(db_session, slug: str):
    user, _ = await db_session.get_or_create_user_by_provider_id(f"{slug}_user")
    org, _ = await db_session.get_or_create_organization_by_provider_id(
        f"{slug}_org", user.id
    )
    await db_session.update_user_selected_organization(user.id, org.id)
    return await db_session.get_user_by_id(user.id), org


@asynccontextmanager
async def _client(user):
    from api.app import app
    from api.services.auth.depends import get_user

    async def as_user():
        return user

    app.dependency_overrides[get_user] = as_user
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_user, None)


# ---------------------------------------------------------------------- #
# Low-balance emails
# ---------------------------------------------------------------------- #
@pytest.fixture
def outbox(monkeypatch):
    sent: list[tuple[str, emails.Email]] = []

    async def fake_send(to, email):
        sent.append((to, email))

    monkeypatch.setattr(emails, "send", fake_send)
    monkeypatch.setattr(emails, "email_enabled", lambda: True)
    monkeypatch.setattr(balance_alerts, "email_enabled", lambda: True)
    monkeypatch.setattr(emails, "UI_APP_URL", "https://app.example.com")
    return sent


async def _wallet(db_session, slug, credit_paise, billing_email="pay@example.com"):
    user, org = await _make_user(db_session, slug)
    plan = await yvos_db.save_plan(
        None,
        name="P",
        price_per_minute_paise=500,
        billing_increment_seconds=1,
        is_default=True,
        is_active=True,
    )
    await billing.enable_billing(org.id, plan.id, credit_paise)
    if billing_email:
        await yvos_db.update_billing_account(org.id, billing_email=billing_email)
    return user, org


async def test_one_email_when_low_one_when_empty_and_topup_rearms(db_session, outbox):
    _, org = await _wallet(db_session, "bal_a", 50000)
    await balance_alerts.sweep()
    assert outbox == []  # healthy

    await billing.adjust_balance(org.id, -42000, "use", None)  # 80 rupees left
    await balance_alerts.sweep()
    await balance_alerts.sweep()
    [(to, low)] = outbox
    assert to == "pay@example.com"
    assert "₹80.00" in low.subject and "about 16 more minutes" in low.text()
    assert "https://app.example.com/billing" in low.text()

    await billing.adjust_balance(org.id, -9000, "use", None)  # below zero
    await balance_alerts.sweep()
    await balance_alerts.sweep()
    assert len(outbox) == 2 and "paused" in outbox[1][1].subject

    # A small top-up that is still low says nothing, but empty warns again.
    await billing.adjust_balance(org.id, 5000, "topup", None)
    await balance_alerts.sweep()
    assert len(outbox) == 2
    await billing.adjust_balance(org.id, -5000, "use", None)
    await balance_alerts.sweep()
    assert len(outbox) == 3

    # A full top-up re-arms the low warning.
    await billing.adjust_balance(org.id, 100000, "topup", None)
    await balance_alerts.sweep()
    await billing.adjust_balance(org.id, -92000, "use", None)
    await balance_alerts.sweep()
    assert len(outbox) == 4 and "Low balance" in outbox[3][1].subject


async def test_a_wallet_that_never_had_money_is_not_warned(db_session, outbox):
    await _wallet(db_session, "bal_b", 0)
    assert await balance_alerts.sweep() == 0
    assert outbox == []


async def test_without_a_billing_email_owners_and_admins_get_it(db_session, outbox):
    owner = await db_session.create_user_with_email("own@example.com", "x")
    org = await db_session.create_organization_with_owner(
        name="Acme", owner_user_id=owner.id
    )
    for address, role in (("adm@example.com", "admin"), ("dev@example.com", "editor")):
        member = await db_session.create_user_with_email(address, "x")
        await db_session.add_organization_member(member.id, org.id, role)
    plan = await yvos_db.save_plan(
        None,
        name="P",
        price_per_minute_paise=500,
        billing_increment_seconds=1,
        is_default=True,
        is_active=True,
    )
    await billing.enable_billing(org.id, plan.id, 5000)
    await balance_alerts.sweep()
    assert sorted(to for to, _ in outbox) == ["adm@example.com", "own@example.com"]
    assert "Acme" in outbox[0][1].subject


async def test_failed_email_is_retried(db_session, outbox, monkeypatch):
    await _wallet(db_session, "bal_c", 5000)
    real = emails.send

    async def broken(to, email):
        raise OSError("smtp down")

    monkeypatch.setattr(emails, "send", broken)
    assert await balance_alerts.sweep() == 0
    monkeypatch.setattr(emails, "send", real)
    assert await balance_alerts.sweep() == 1


async def test_no_smtp_means_no_alert_is_used_up(db_session, outbox, monkeypatch):
    await _wallet(db_session, "bal_d", 5000)
    monkeypatch.setattr(balance_alerts, "email_enabled", lambda: False)
    assert await balance_alerts.sweep() == 0
    monkeypatch.setattr(balance_alerts, "email_enabled", lambda: True)
    assert await balance_alerts.sweep() == 1


async def test_a_broken_alert_sweep_never_fails_billing(monkeypatch):
    from api.tasks import yvos_billing

    async def ok(_ctx):
        return {"calls_charged": 1}

    async def boom():
        raise RuntimeError("x")

    monkeypatch.setattr(yvos_billing, "sweep", ok)
    monkeypatch.setattr(balance_alerts, "sweep", boom)
    assert await yvos_billing.yvos_billing_sweep({}) == {"calls_charged": 1}


# ---------------------------------------------------------------------- #
# Sign-in limits
# ---------------------------------------------------------------------- #
PEER = "172.18.0.5"  # the tunnel / proxy container


def _auth_app():
    app = FastAPI()
    seen = []

    @app.post("/api/v1/auth/login")
    async def login(request: Request):
        body = await request.json()  # the body must arrive intact
        seen.append(body["email"])
        if body["password"] == "boom":
            raise HTTPException(503, "down")
        if body["password"] != "right":
            raise HTTPException(401, "Invalid email or password")
        return {"ok": True}

    @app.post("/api/v1/auth/signup")
    async def signup():
        return {"ok": True}

    @app.post("/api/v1/other")
    async def other():
        return {"ok": True}

    app.add_middleware(auth_limits.AuthRateLimitMiddleware)
    app.state.seen = seen
    return app


def _http(app, peer=PEER):
    return AsyncClient(
        transport=ASGITransport(app=app, client=(peer, 1)), base_url="http://test"
    )


def _public_ip():
    n = uuid4().int
    return f"49.{n % 250 + 1}.{(n >> 8) % 250 + 1}.{(n >> 16) % 250 + 1}"


async def _login(client, email, password, ip):
    return await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers={"CF-Connecting-IP": ip},
    )


async def test_wrong_passwords_are_blocked_then_others_still_get_in():
    app, ip, email = _auth_app(), _public_ip(), f"{uuid4().hex}@example.com"
    async with _http(app) as c:
        for _ in range(8):
            assert (await _login(c, email, "bad", ip)).status_code == 401
        blocked = await _login(c, email.upper(), "right", ip)
        assert blocked.status_code == 429
        assert "try again in 15 minutes" in blocked.json()["detail"]
        assert 0 < int(blocked.headers["retry-after"]) <= 900
        assert len(app.state.seen) == 8  # never reached the password check

        # The real owner elsewhere, and another person here, are unaffected.
        assert (await _login(c, email, "right", _public_ip())).status_code == 200
        other = f"{uuid4().hex}@example.com"
        assert (await _login(c, other, "right", ip)).status_code == 200


async def test_signing_in_clears_the_counter_and_outages_do_not_count():
    app, ip, email = _auth_app(), _public_ip(), f"{uuid4().hex}@example.com"
    async with _http(app) as c:
        for _ in range(3):
            for _ in range(7):
                assert (await _login(c, email, "bad", ip)).status_code == 401
            assert (await _login(c, email, "right", ip)).status_code == 200
        for _ in range(12):
            assert (await _login(c, email, "boom", ip)).status_code == 503
        assert (await _login(c, email, "right", ip)).status_code == 200


async def test_one_address_guessing_many_accounts_is_blocked():
    app, ip = _auth_app(), _public_ip()
    async with _http(app) as c:
        codes = [
            (await _login(c, f"{uuid4().hex}@example.com", "bad", ip)).status_code
            for _ in range(41)
        ]
    assert codes == [401] * 40 + [429]


async def test_parallel_guesses_cannot_slip_past():
    import asyncio

    app, ip, email = _auth_app(), _public_ip(), f"{uuid4().hex}@example.com"
    async with _http(app) as c:
        replies = await asyncio.gather(
            *(_login(c, email, "bad", ip) for _ in range(30))
        )
    assert sum(r.status_code == 401 for r in replies) == 8


async def test_signup_limit_and_untouched_paths():
    app, ip = _auth_app(), _public_ip()
    async with _http(app) as c:
        h = {"CF-Connecting-IP": ip}
        codes = [
            (await c.post("/api/v1/auth/signup", json={}, headers=h)).status_code
            for _ in range(21)
        ]
        assert codes == [200] * 20 + [429]
        assert (await c.post("/api/v1/other", headers=h)).status_code == 200


async def test_redis_outage_or_switch_off_lets_everyone_in(monkeypatch):
    app, ip, email = _auth_app(), _public_ip(), f"{uuid4().hex}@example.com"

    def down():
        raise ConnectionError("redis down")

    async with _http(app) as c:
        with monkeypatch.context() as m:
            m.setattr(auth_limits, "_redis", down)
            for _ in range(10):
                assert (await _login(c, email, "bad", ip)).status_code == 401
            assert (await _login(c, email, "right", ip)).status_code == 200
        monkeypatch.setenv("YVOS_AUTH_LIMITS", "false")
        for _ in range(10):
            assert (await _login(c, email, "bad", ip)).status_code == 401


def _scope(peer, **headers):
    return {
        "client": (peer, 1),
        "headers": [
            (k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()
        ],
    }


def test_client_address_only_trusts_headers_from_our_own_network():
    address = auth_limits.client_address
    assert address(_scope(PEER, cf_connecting_ip="49.36.1.2")) == "49.36.1.2"
    # nginx appends the real peer last; earlier entries are caller-written.
    assert address(_scope(PEER, x_forwarded_for="8.8.8.8, 49.36.1.2")) == "49.36.1.2"
    # A direct caller cannot pretend to be someone else.
    assert address(_scope("49.36.9.9", cf_connecting_ip="8.8.8.8")) == "49.36.9.9"
    # People behind one private gateway are never blocked as a group.
    assert address(_scope(PEER)) is None
    assert address(_scope("testclient")) is None
    assert (
        address(_scope(PEER, cf_connecting_ip="2405:201:1:2:3:4:5:6"))
        == "2405:201:1:2::/64"
    )


async def test_real_app_login_is_limited_with_cors_headers(db_session):
    from api.app import app

    ip, email = _public_ip(), f"{uuid4().hex}@example.com"
    async with _http(app) as c:
        replies = [
            await c.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "wrong-pass"},
                headers={"CF-Connecting-IP": ip, "Origin": "http://localhost:3010"},
            )
            for _ in range(9)
        ]
    assert replies[-1].status_code == 429
    assert replies[-1].headers["access-control-allow-origin"] == "*"


# ---------------------------------------------------------------------- #
# Simulated callers
# ---------------------------------------------------------------------- #
def _turn(user, agent):
    return {
        "user_message": {"text": user} if user else None,
        "assistant_message": {"text": agent} if agent else None,
    }


@pytest.fixture
def fake_chat(monkeypatch):
    """A text chat with canned turns and a scripted model."""
    state = SimpleNamespace(turns=[], completed=False, reply="", asked=[])

    async def load(workflow_id, run_id, organization_id):
        return SimpleNamespace(is_completed=state.completed), state.turns

    async def ask(run_id, system, messages):
        state.asked.append((system, messages))
        return state.reply

    monkeypatch.setattr(simulator, "load_turns", load)
    monkeypatch.setattr(simulator, "_ask", ask)
    return state


async def _next(persona="Ravi, wants a table for 4"):
    return await simulator.next_caller_line(
        workflow_id=1, run_id=1, organization_id=1, persona=persona
    )


async def test_caller_line_flips_roles_and_reads_the_hangup(fake_chat):
    fake_chat.turns = [_turn(None, "Hello!"), _turn("Hi", "How can I help?")]
    fake_chat.reply = '"Thanks, bye." [END]'
    assert await _next() == ("Thanks, bye.", True)
    system, messages = fake_chat.asked[0]
    assert "Ravi, wants a table for 4" in system and "{end}" not in system
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert messages[0]["content"].endswith("Hello!")
    assert messages[1]["content"] == "Hi"


async def test_caller_opens_when_the_agent_stays_silent(fake_chat):
    fake_chat.reply = "Hello?"
    assert await _next() == ("Hello?", False)
    fake_chat.turns = [_turn("Hello?", None)]
    await _next()
    assert fake_chat.asked[-1][1][-1]["role"] == "user"


async def test_a_test_cannot_run_forever_or_after_the_end(fake_chat):
    fake_chat.turns = [_turn("a", "b")] * simulator.MAX_TURNS
    with pytest.raises(simulator.SimulatorError):
        await _next()
    fake_chat.turns, fake_chat.completed = [], True
    with pytest.raises(simulator.SimulatorError):
        await _next()


def test_verdict_never_turns_a_bad_reply_into_a_pass():
    criteria = ["Asks for the date", "Confirms the booking"]
    good = json.dumps(
        {
            "results": [
                {"check": 2, "passed": True, "reason": "ok"},
                {"check": "1", "passed": True, "reason": "asked"},
            ],
            "summary": "Good",
        }
    )
    verdict = simulator.read_verdict(f"```json\n{good}\n```", criteria)
    assert verdict["passed"] and verdict["results"][0]["reason"] == "asked"

    one_missing = json.dumps({"results": [{"check": 1, "passed": True}]})
    assert not simulator.read_verdict(one_missing, criteria)["passed"]
    as_text = json.dumps({"results": [{"check": 1, "passed": "false"}]})
    assert not simulator.read_verdict(as_text, criteria)["results"][0]["passed"]
    for junk in ("I think it went well", "", "[1, 2]", '{"results": 5}'):
        assert not simulator.read_verdict(junk, criteria)["passed"]


async def test_cases_are_saved_and_private_to_the_workspace(
    db_session, fake_chat, monkeypatch
):
    user, org = await _make_user(db_session, "sim_a")
    stranger, _ = await _make_user(db_session, "sim_b")
    wf = await db_session.create_workflow(
        "wf", {"nodes": [], "edges": []}, user.id, org.id
    )
    base = f"/api/v1/yvos/workflows/{wf.id}/simulator"
    body = {"name": " Rude ", "persona": "Angry", "criteria": ["Stays calm", " "]}
    async with _client(user) as c:
        created = await c.post(f"{base}/cases", json=body)
        assert created.status_code == 200, created.text
        case = created.json()
        assert case["name"] == "Rude" and case["criteria"] == ["Stays calm"]
        assert case["max_turns"] == 10 and case["last_result"] is None
        blank = await c.post(f"{base}/cases", json={**body, "persona": "  "})
        assert blank.status_code == 422
        too_long = await c.post(f"{base}/cases", json={**body, "max_turns": 99})
        assert too_long.status_code == 422

        fake_chat.turns = [_turn("Hi", "Hello")]
        fake_chat.reply = '{"results":[{"check":1,"passed":true,"reason":"calm"}]}'
        done = await c.post(
            f"{base}/runs/7/evaluate",
            json={"criteria": case["criteria"], "test_case_id": case["id"]},
        )
        assert done.json()["passed"] is True
        [listed] = (await c.get(f"{base}/cases")).json()
        assert listed["last_result"]["workflow_run_id"] == 7 and listed["last_run_at"]
        renamed = await c.put(
            f"{base}/cases/{case['id']}", json={**body, "name": "Calm"}
        )
        assert renamed.json()["name"] == "Calm"

    async with _client(stranger) as c:
        assert (await c.get(f"{base}/cases")).status_code == 404
        assert (await c.delete(f"{base}/cases/{case['id']}")).status_code == 404

    async with _client(user) as c:
        assert (await c.delete(f"{base}/cases/{case['id']}")).status_code == 200
        assert (await c.get(f"{base}/cases")).json() == []


async def test_a_run_of_another_workspace_cannot_be_read(db_session):
    user, org = await _make_user(db_session, "sim_c")
    stranger, _ = await _make_user(db_session, "sim_d")
    wf = await db_session.create_workflow(
        "wf", {"nodes": [], "edges": []}, user.id, org.id
    )
    run = await db_session.create_workflow_run(
        "r", wf.id, "textchat", user.id, organization_id=org.id
    )
    await db_session.ensure_workflow_run_text_session(
        run.id, session_data={}, checkpoint={}
    )
    url = f"/api/v1/yvos/workflows/{wf.id}/simulator/runs/{run.id}/next-line"
    async with _client(stranger) as c:
        assert (await c.post(url, json={"persona": "x"})).status_code == 404


# ---------------------------------------------------------------------- #
# Public page settings
# ---------------------------------------------------------------------- #
async def test_public_pages_are_off_until_switched_on(monkeypatch):
    from api.app import app

    monkeypatch.delenv("YVOS_PUBLIC_PAGES", raising=False)
    monkeypatch.setenv("YVOS_PRICING_PAGE", "true")
    monkeypatch.setenv("YVOS_SELLER_NAME", "Acme Pvt Ltd")
    monkeypatch.setenv("YVOS_CONTACT_EMAIL", "help@example.com")
    async with _http(app) as c:
        off = (await c.get("/api/v1/public/yvos/site")).json()
        assert off["enabled"] is False and off["pricing"] is False
        assert off["company"] == "" and off["email"] == ""
        monkeypatch.setenv("YVOS_PUBLIC_PAGES", "true")
        on = (await c.get("/api/v1/public/yvos/site")).json()
        monkeypatch.delenv("YVOS_PRICING_PAGE")
        legal_only = (await c.get("/api/v1/public/yvos/site")).json()
    assert on["pricing"] is True
    assert legal_only["enabled"] is True and legal_only["pricing"] is False
    assert on["enabled"] and on["company"] == "Acme Pvt Ltd"
    assert on["email"] == "help@example.com" and on["gst_percent"] == 18
