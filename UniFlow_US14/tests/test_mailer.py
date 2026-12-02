"""SMTP backend of the verification email (no real network: smtplib is mocked)."""
import smtplib

import pytest

from uniflow import mailer
from uniflow.mailer import MailError, format_sender, send_mail, smtp_password


@pytest.mark.parametrize("raw, expected", [
    ("UniFlow <uniflow02@gmail.com>", "UniFlow <uniflow02@gmail.com>"),
    ("UniFlow uniflow02@gmail.com", "UniFlow <uniflow02@gmail.com>"),   # brackets forgotten
    ('"UniFlow <uniflow02@gmail.com>"', "UniFlow <uniflow02@gmail.com>"),
    ("uniflow02@gmail.com", "uniflow02@gmail.com"),
])
def test_format_sender(raw, expected):
    assert format_sender(raw) == expected


def test_app_password_spaces_removed():
    assert smtp_password("abcd efgh ijkl mnop") == "abcdefghijklmnop"
    assert smtp_password(None) == ""


class FakeSMTP:
    sent, logins = [], []
    fail_login = False

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        pass

    def login(self, user, password):
        if FakeSMTP.fail_login:
            raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")
        FakeSMTP.logins.append((user, password))

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


@pytest.fixture
def smtp_app(app, monkeypatch):
    FakeSMTP.sent, FakeSMTP.logins, FakeSMTP.fail_login = [], [], False
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    # monkeypatch.setitem restores every key after the test. `app` is session-scoped:
    # app.config.update(...) here used to leave MAIL_BACKEND="smtp" for ALL later tests,
    # which then tried to log in to the real smtp.gmail.com and got 503 on /api/register.
    for key, value in dict(MAIL_BACKEND="smtp", MAIL_SERVER="smtp.gmail.com", MAIL_PORT=587,
                           MAIL_USE_TLS=True, MAIL_USE_SSL=False, MAIL_USERNAME="uniflow02@gmail.com",
                           MAIL_PASSWORD="abcd efgh ijkl mnop",
                           MAIL_FROM="UniFlow uniflow02@gmail.com").items():
        monkeypatch.setitem(app.config, key, value)
    return app


def test_smtp_sends_with_valid_from_and_clean_password(smtp_app):
    with smtp_app.app_context():
        send_mail("dana@gmail.com", "UniFlow verification code: 123456", "body")
    assert FakeSMTP.logins == [("uniflow02@gmail.com", "abcdefghijklmnop")]
    msg = FakeSMTP.sent[0]
    assert msg["From"] == "UniFlow <uniflow02@gmail.com>" and msg["To"] == "dana@gmail.com"


def test_smtp_wrong_password_raises_mail_error(smtp_app):
    FakeSMTP.fail_login = True
    with smtp_app.app_context(), pytest.raises(MailError):
        send_mail("dana@gmail.com", "subject", "body")
    assert FakeSMTP.sent == []


def test_smtp_requires_credentials(smtp_app, monkeypatch):
    monkeypatch.setitem(smtp_app.config, "MAIL_PASSWORD", None)
    with smtp_app.app_context(), pytest.raises(MailError, match="MAIL_USERNAME and MAIL_PASSWORD"):
        send_mail("dana@gmail.com", "subject", "body")
    assert FakeSMTP.sent == []


def test_smtp_requires_encrypted_transport(smtp_app, monkeypatch):
    monkeypatch.setitem(smtp_app.config, "MAIL_USE_TLS", False)
    monkeypatch.setitem(smtp_app.config, "MAIL_USE_SSL", False)
    with smtp_app.app_context(), pytest.raises(MailError, match="MAIL_USE_TLS or MAIL_USE_SSL"):
        send_mail("dana@gmail.com", "subject", "body")
    assert FakeSMTP.sent == []


def test_mail_check_command_uses_smtp_backend(smtp_app):
    result = smtp_app.test_cli_runner().invoke(args=["mail-check", "test@example.com"])
    assert result.exit_code == 0, result.output
    assert "SMTP accepted" in result.output
    assert len(FakeSMTP.sent) == 1
    assert FakeSMTP.sent[0]["To"] == "test@example.com"
