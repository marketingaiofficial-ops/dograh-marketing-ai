"""YourVoiceOS account emails (fork, add-only): welcome, new sign-up alert,
password reset, and the branded email builder."""

from __future__ import annotations

import time

import pytest
from sqlalchemy import select

from api.db.yvos_models import YvosCounterModel, YvosPasswordResetModel
from api.services.yvos import account_emails, emails


@pytest.fixture
def outbox(monkeypatch):
    """Capture emails instead of sending them."""
    sent: list[tuple[str, emails.Email]] = []

    async def fake_send(to, email):
        sent.append((to, email))

    monkeypatch.setattr(emails, "send", fake_send)
    monkeypatch.setattr(emails, "email_enabled", lambda: True)
    monkeypatch.setattr(account_emails, "email_enabled", lambda: True)
    monkeypatch.setattr(emails, "UI_APP_URL", "https://app.example.com")
    monkeypatch.setattr(account_emails, "hash_password", lambda p: f"hashed:{p}")
    return sent


def to(outbox, address):
    return [e for addr, e in outbox if addr == address]


async def set_cutoff(async_session, seconds_from_now: int):
    row = await async_session.get(YvosCounterModel, account_emails.CUTOFF_COUNTER)
    value = int(time.time()) + seconds_from_now
    if row is None:
        async_session.add(
            YvosCounterModel(name=account_emails.CUTOFF_COUNTER, value=value)
        )
    else:
        row.value = value
    await async_session.flush()


# ---------------------------------------------------------------------- #
# Email builder
# ---------------------------------------------------------------------- #
def test_email_has_plain_and_branded_html_parts_and_escapes(monkeypatch):
    monkeypatch.setenv("SMTP_FROM", "YourVoiceOS <team@example.com>")
    email = emails.invitation(
        workspace="<Acme & Co>",
        role="admin",
        inviter="o@x.com",
        url="https://app.example.com/invite/t?a=1&b=2",
    )
    message = email.message("a@example.com")
    assert message["Subject"] == "o@x.com invited you to <Acme & Co> on YourVoiceOS"
    text = message.get_body(("plain",)).get_content()
    html = message.get_body(("html",)).get_content()
    assert "https://app.example.com/invite/t?a=1&b=2" in text
    assert "&lt;Acme &amp; Co&gt;" in html and "<Acme & Co>" not in html
    assert 'href="https://app.example.com/invite/t?a=1&amp;b=2"' in html
    assert "Accept invitation" in html and "Admin" in text
    assert "manage" in text.lower()  # what the role can do


def test_every_email_builds(monkeypatch):
    monkeypatch.setenv("SMTP_FROM", "team@example.com")
    for email in [
        emails.welcome(name=None, workspace="Acme", joined_by_invite=True),
        emails.welcome(name="Asha", workspace=None, joined_by_invite=False),
        emails.invitation_accepted(member="b@x.com", workspace="Acme", role="viewer"),
        emails.role_changed(workspace="Acme", old="viewer", new="editor", by=None),
        emails.password_reset(url="https://x/r?token=t", minutes=30),
        emails.password_changed(),
        emails.new_signup_alert(email="n@x.com", workspace="N", joined_by_invite=False),
    ]:
        message = email.message("a@example.com")
        assert message.get_body(("plain",)).get_content()
        assert "<html" in message.get_body(("html",)).get_content()


async def test_notify_never_raises(monkeypatch):
    async def broken(to, email):
        raise OSError("smtp down")

    monkeypatch.setattr(emails, "send", broken)
    monkeypatch.setattr(emails, "email_enabled", lambda: True)
    assert await emails.notify("a@example.com", emails.password_changed()) is False
    monkeypatch.setattr(emails, "email_enabled", lambda: False)
    assert await emails.notify("a@example.com", emails.password_changed()) is False


# ---------------------------------------------------------------------- #
# Welcome + admin sign-up alert
# ---------------------------------------------------------------------- #
async def test_new_sign_ups_get_one_welcome_and_admins_get_an_alert(
    db_session, async_session, outbox
):
    await set_cutoff(async_session, -3600)
    admin = await db_session.create_user_with_email("boss@example.com", "x")
    admin.is_superuser = True
    await async_session.flush()

    owner = await db_session.create_user_with_email("new@example.com", "x")
    await db_session.create_organization_with_owner(
        name="New Co", owner_user_id=owner.id
    )
    joiner = await db_session.create_user_with_email("joiner@example.com", "x")
    org = await db_session.create_organization_with_owner(
        name="Team", owner_user_id=admin.id
    )
    await db_session.add_organization_member(joiner.id, org.id, "editor")

    await account_emails.sweep()

    [welcome] = to(outbox, "new@example.com")
    assert welcome.subject == "Welcome to YourVoiceOS"
    assert "create an agent" in welcome.text()
    [joined] = to(outbox, "joiner@example.com")
    assert "member of Team" in joined.text()
    alerts = [e.subject for e in to(outbox, "boss@example.com")]
    assert "New sign-up: new@example.com" in alerts
    assert "New sign-up: joiner@example.com" in alerts
    # The admin is never alerted about their own sign-up.
    assert "New sign-up: boss@example.com" not in alerts

    # Once only.
    before = len(outbox)
    await account_emails.sweep()
    assert len(outbox) == before


async def test_people_who_signed_up_before_the_feature_get_nothing(
    db_session, async_session, outbox
):
    await db_session.create_user_with_email("old@example.com", "x")
    await set_cutoff(async_session, 3600)
    await account_emails.sweep()
    assert to(outbox, "old@example.com") == []


async def test_a_failed_welcome_is_retried_on_the_next_sweep(
    db_session, async_session, outbox, monkeypatch
):
    await set_cutoff(async_session, -3600)
    await db_session.create_user_with_email("retry@example.com", "x")

    real = emails.send

    async def broken(to, email):
        raise OSError("smtp down")

    monkeypatch.setattr(emails, "send", broken)
    await account_emails.sweep()
    assert to(outbox, "retry@example.com") == []

    monkeypatch.setattr(emails, "send", real)
    await account_emails.sweep()
    assert len(to(outbox, "retry@example.com")) == 1


async def test_sweep_does_nothing_without_smtp(
    db_session, async_session, outbox, monkeypatch
):
    monkeypatch.setattr(account_emails, "email_enabled", lambda: False)
    await set_cutoff(async_session, -3600)
    await db_session.create_user_with_email("quiet@example.com", "x")
    assert await account_emails.sweep() == {"welcome": 0, "signup_alert": 0}
    assert outbox == []


# ---------------------------------------------------------------------- #
# Password reset
# ---------------------------------------------------------------------- #
def _token_from(email: emails.Email) -> str:
    return email.button_url.split("token=", 1)[1]


async def test_password_reset_full_flow(db_session, outbox):
    user = await db_session.create_user_with_email("reset@example.com", "old")
    version = user.password_version

    await account_emails.request_reset("  Reset@Example.com ")
    [mail] = to(outbox, "reset@example.com")
    assert mail.subject == "Reset your YourVoiceOS password"
    assert mail.button_url.startswith(
        "https://app.example.com/auth/reset-password?token="
    )
    token = _token_from(mail)
    assert await account_emails.check_reset(token) is True

    with pytest.raises(account_emails.ResetError):
        await account_emails.confirm_reset(token, "short")
    # A too-short password does not use up the link.
    assert await account_emails.check_reset(token) is True

    await account_emails.confirm_reset(token, "a-new-password")
    user = await db_session.get_user_by_id(user.id)
    assert user.password_hash == "hashed:a-new-password"
    assert user.password_version != version  # signed out everywhere
    assert [e.subject for e in to(outbox, "reset@example.com")][-1] == (
        "Your YourVoiceOS password was changed"
    )

    # The link works once.
    assert await account_emails.check_reset(token) is False
    with pytest.raises(account_emails.ResetError):
        await account_emails.confirm_reset(token, "another-password")


async def test_a_new_link_cancels_older_ones_once_used(db_session, outbox):
    await db_session.create_user_with_email("two@example.com", "old")
    await account_emails.request_reset("two@example.com")
    await account_emails.request_reset("two@example.com")
    first, second = [_token_from(e) for e in to(outbox, "two@example.com")]
    await account_emails.confirm_reset(second, "a-new-password")
    assert await account_emails.check_reset(first) is False


async def test_unknown_email_is_silent_and_requests_are_limited(db_session, outbox):
    await account_emails.request_reset("nobody@example.com")
    assert outbox == []

    await db_session.create_user_with_email("many@example.com", "old")
    for _ in range(5):
        await account_emails.request_reset("many@example.com")
    assert len(to(outbox, "many@example.com")) == account_emails.RESETS_PER_HOUR


async def test_expired_and_made_up_links_fail(db_session, async_session, outbox):
    await db_session.create_user_with_email("late@example.com", "old")
    await account_emails.request_reset("late@example.com")
    token = _token_from(to(outbox, "late@example.com")[0])
    row = (
        (await async_session.execute(select(YvosPasswordResetModel)))
        .scalars()
        .all()[-1]
    )
    from datetime import UTC, datetime, timedelta

    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await async_session.flush()
    assert await account_emails.check_reset(token) is False
    assert await account_emails.check_reset("made-up-token-value") is False
    with pytest.raises(account_emails.ResetError):
        await account_emails.confirm_reset(token, "a-new-password")


async def test_reset_is_refused_without_smtp(monkeypatch):
    monkeypatch.setattr(account_emails, "email_enabled", lambda: False)
    assert account_emails.reset_available() is False
    with pytest.raises(account_emails.ResetError):
        await account_emails.request_reset("a@example.com")


# ---------------------------------------------------------------------- #
# Public routes
# ---------------------------------------------------------------------- #
async def test_public_reset_routes(db_session, outbox, monkeypatch):
    from httpx import ASGITransport, AsyncClient

    from api.app import app
    from api.services.auth import depends

    monkeypatch.setattr(depends, "AUTH_PROVIDER", "local")
    await db_session.create_user_with_email("route@example.com", "old")
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as http:
        base = "/api/v1/public/yvos/password-reset"
        assert (await http.get(base)).json() == {"available": True}
        res = await http.post(f"{base}/request", json={"email": "route@example.com"})
        assert res.status_code == 200
        unknown = await http.post(f"{base}/request", json={"email": "x@example.com"})
        assert unknown.json() == res.json()  # never reveals who has an account
        token = _token_from(to(outbox, "route@example.com")[0])
        check = await http.get(f"{base}/check", params={"token": token})
        assert check.json() == {"available": True}
        bad = await http.post(
            f"{base}/confirm", json={"token": token, "password": "short"}
        )
        assert bad.status_code == 400
        ok = await http.post(
            f"{base}/confirm", json={"token": token, "password": "a-new-password"}
        )
        assert ok.status_code == 200, ok.text

        monkeypatch.setattr(depends, "AUTH_PROVIDER", "stack")
        assert (await http.get(base)).status_code >= 400
