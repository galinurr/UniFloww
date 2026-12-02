"""Outgoing email.

Backends (config MAIL_BACKEND):
  smtp    - real email through MAIL_SERVER (Gmail, Outlook, Mailtrap, ...)
  console - the email is printed to the server log (local development without SMTP)
  memory  - the email is appended to app.extensions["mail_outbox"] (tests)
"""
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

from flask import current_app


class MailError(Exception):
    """The email could not be sent."""


_SENDER_RE = re.compile(r"^(?P<name>.*?)\s*<?(?P<addr>[^\s<>\"']+@[^\s<>\"']+)>?$")


def format_sender(value):
    """MAIL_FROM -> a valid From header.

    Accepts "UniFlow <a@b.com>", "a@b.com" and the common mistake
    "UniFlow a@b.com" (no angle brackets), which SMTP servers reject."""
    value = (value or "").strip().strip("\"'").strip()
    name, addr = parseaddr(value)
    if addr and "@" in addr and " " not in addr:
        return formataddr((name, addr))
    m = _SENDER_RE.match(value)
    if m:
        return formataddr((m.group("name").strip().strip("\"'"), m.group("addr")))
    return value


def smtp_password(value):
    """Gmail shows App Passwords as 'abcd efgh ijkl mnop'; spaces are not part of it."""
    return re.sub(r"\s+", "", value or "")


def send_mail(to, subject, body, meta=None):
    cfg = current_app.config
    backend = cfg.get("MAIL_BACKEND", "console")

    if backend == "memory":
        current_app.extensions.setdefault("mail_outbox", []).append(
            {"to": to, "subject": subject, "body": body, **(meta or {})})
        return

    if backend == "console":
        print("\n" + "=" * 60
              + "\n EMAIL (console backend - not really sent)"
              + f"\n To: {to}\n Subject: {subject}\n\n{body}\n"
              + "=" * 60 + "\n", flush=True)
        return

    if backend != "smtp":
        raise MailError(f"Unknown MAIL_BACKEND '{backend}'.")
    if not cfg.get("MAIL_SERVER"):
        current_app.logger.error("MAIL_SERVER is not configured; cannot send email to %s", to)
        raise MailError("MAIL_SERVER is not configured.")
    if not cfg.get("MAIL_USERNAME") or not cfg.get("MAIL_PASSWORD"):
        raise MailError("MAIL_USERNAME and MAIL_PASSWORD are required for SMTP sending.")
    if not cfg.get("MAIL_USE_SSL") and not cfg.get("MAIL_USE_TLS"):
        raise MailError("Enable MAIL_USE_TLS or MAIL_USE_SSL to protect SMTP credentials.")
    from_addr = format_sender(cfg.get("MAIL_FROM"))
    if not parseaddr(from_addr)[1]:
        raise MailError("MAIL_FROM must contain a valid email address.")

    msg = EmailMessage()
    msg["From"] = from_addr
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)

    host, port = cfg["MAIL_SERVER"], cfg["MAIL_PORT"]
    context = ssl.create_default_context()
    try:
        if cfg.get("MAIL_USE_SSL"):
            smtp = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
        else:
            smtp = smtplib.SMTP(host, port, timeout=15)
        with smtp:
            if not cfg.get("MAIL_USE_SSL") and cfg.get("MAIL_USE_TLS"):
                smtp.starttls(context=context)
            if cfg.get("MAIL_USERNAME"):
                smtp.login(cfg["MAIL_USERNAME"], smtp_password(cfg.get("MAIL_PASSWORD")))
            smtp.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        current_app.logger.error(
            "SMTP login failed for %s (%s). For Gmail, MAIL_PASSWORD must be a 16-letter "
            "App Password (Google Account -> Security -> 2-Step Verification -> App passwords), "
            "not the normal account password.", cfg.get("MAIL_USERNAME"), exc)
        raise MailError("SMTP authentication failed.") from exc
    except (smtplib.SMTPException, OSError) as exc:
        current_app.logger.exception("Sending email to %s failed", to)
        raise MailError(str(exc)) from exc
