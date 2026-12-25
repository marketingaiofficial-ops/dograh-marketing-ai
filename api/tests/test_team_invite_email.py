"""SMTP delivery for YourVoiceOS team invitations."""

from api.services import team_invite_email as mail


class FakeSMTP:
    instances = []

    def __init__(self, host, port, timeout=None, **kwargs):
        self.host, self.port, self.calls = host, port, []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user, password))

    def send_message(self, message):
        self.calls.append(("send", message))


async def test_sends_invitation_with_link(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "2525")
    monkeypatch.setenv("SMTP_USERNAME", "u")
    monkeypatch.setenv("SMTP_PASSWORD", "p")
    monkeypatch.setenv("SMTP_FROM", "YourVoiceOS <team@example.com>")
    monkeypatch.setattr(mail, "UI_APP_URL", "https://app.example.com/")
    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)
    assert mail.email_enabled()

    await mail.send_invitation_email(
        to="a@example.com",
        workspace="Acme",
        role="Editor",
        inviter="o@x.com",
        token="t1",
    )
    smtp = FakeSMTP.instances[-1]
    assert (smtp.host, smtp.port) == ("smtp.example.com", 2525)
    assert smtp.calls[0] == "starttls"
    assert smtp.calls[1] == ("login", "u", "p")
    message = smtp.calls[2][1]
    assert message["To"] == "a@example.com"
    assert message["Subject"] == "o@x.com invited you to Acme on YourVoiceOS"
    text = message.get_body(("plain",)).get_content()
    html = message.get_body(("html",)).get_content()
    assert "https://app.example.com/invite/t1" in text
    assert 'href="https://app.example.com/invite/t1"' in html
    assert "Accept invitation" in html and "Developer" in text
    # Headers well-behaved senders always set.
    assert message["Date"]
    assert message["Message-ID"].endswith("@example.com>")
    assert message["Reply-To"] is None


def test_links_are_public(monkeypatch):
    for url, public in [
        ("http://localhost:3010", False),
        ("http://127.0.0.1:3010/", False),
        ("https://app.yourmarketingai.com", True),
    ]:
        monkeypatch.setattr(mail, "UI_APP_URL", url)
        assert mail.links_are_public() is public


def test_reply_to_is_optional(monkeypatch):
    from api.services.yvos import emails

    monkeypatch.setenv("SMTP_FROM", "YourVoiceOS <team@example.com>")
    monkeypatch.setenv("SMTP_REPLY_TO", "support@example.com")
    message = emails.invitation(
        workspace="Acme", role="viewer", inviter=None, url="https://x/invite/t"
    ).message("a@example.com")
    assert message["Reply-To"] == "support@example.com"
    assert "as Member" in message.get_body(("plain",)).get_content()


def test_disabled_without_settings(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.setenv("SMTP_FROM", "x@example.com")
    assert not mail.email_enabled()
