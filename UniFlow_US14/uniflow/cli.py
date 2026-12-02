"""`flask seed` — departments, staff/admin accounts, the forms catalogue and
the procedures knowledge base (US6). Idempotent.
Staff and admin accounts are created only here, never via /api/register."""
import os

import click
from flask import current_app
from werkzeug.security import generate_password_hash

from .extensions import db
from .knowledge import seed_knowledge
from .models import Department, User, UserRole
from .verification import now_utc

DEPARTMENTS = [
    ("ADM", "Admissions Office"),
    ("REG", "Registrar's Office"),
    ("DEAN", "Dean's Office"),
    ("ACAD", "Academic Affairs"),
    ("FIN", "Finance and Accounting"),
    ("DORM", "Student Housing"),
    ("MIL", "Military Department"),
    ("IT", "IT Services"),
]

DEV_DEFAULTS = {
    "staff": ("staff@uniflow.edu", "Staff Member", "Staff-Password-2026"),
    "admin": ("admin@uniflow.edu", "System Administrator", "Admin-Password-2026"),
}


def _account(role):
    prefix = f"SEED_{role.upper()}_"
    email_d, name_d, pass_d = DEV_DEFAULTS[role]
    email = os.environ.get(prefix + "EMAIL", email_d).strip().lower()
    password = os.environ.get(prefix + "PASSWORD")
    if not password:
        if current_app.config["ENV_NAME"] == "production":
            raise click.ClickException(f"Set {prefix}PASSWORD before seeding production.")
        password = pass_d
        click.echo(f"  ! {prefix}PASSWORD not set, using the development default for {email}")
    return email, os.environ.get(prefix + "NAME", name_d), password


def seed_departments():
    for code, name in DEPARTMENTS:
        dep = Department.query.filter_by(code=code).first()
        if dep is None:
            db.session.add(Department(code=code, name=name))
        else:
            dep.name = name
    db.session.commit()


def register_cli(app):
    @app.cli.command("seed")
    def seed():
        """Create departments, staff/admin accounts, forms and FAQ."""
        seed_departments()
        click.echo(f"Departments: {len(DEPARTMENTS)}")
        forms, faq = seed_knowledge()
        click.echo(f"Forms: {forms}, FAQ entries: {faq}")

        for role in ("staff", "admin"):
            email, name, password = _account(role)
            if User.query.filter_by(email=email).first():
                click.echo(f"  {role}: {email} already exists")
                continue
            now = now_utc()  # seeded accounts are trusted: no email code, no welcome tour
            db.session.add(User(full_name=name, email=email, role=UserRole(role),
                                password_hash=generate_password_hash(password),
                                email_verified_at=now, onboarded_at=now))
            click.echo(f"  {role}: {email} created")
        db.session.commit()
        click.echo("Seed complete.")

    @app.cli.command("mail-check")
    @click.argument("recipient")
    def mail_check(recipient):
        """Send one SMTP test message: flask mail-check you@example.com."""
        from email.utils import parseaddr
        from .mailer import MailError, send_mail

        if parseaddr(recipient)[1] != recipient or "@" not in recipient:
            raise click.ClickException("Enter one valid recipient email address.")
        if current_app.config["MAIL_BACKEND"] != "smtp":
            raise click.ClickException("Set MAIL_BACKEND=smtp in .env first (console does not deliver mail).")
        try:
            send_mail(recipient, "UniFlow: SMTP test",
                      "Your UniFlow SMTP configuration can send email. "
                      "You can now register and receive a verification code.\n")
        except MailError as exc:
            raise click.ClickException(f"SMTP test failed: {exc}") from exc
        click.echo(f"SMTP accepted the message for {recipient}. Check Inbox and Spam.")

    @app.cli.command("request-status")
    @click.argument("ref")
    @click.argument("status")
    @click.option("--note", default=None, help="Message for the student (required for needs_info).")
    def request_status(ref, status, note):
        """US10 demo: change a request's status, e.g. flask request-status REQ-000001 in_review"""
        from .notifications import StatusChangeError, change_status, find_request
        req = find_request(ref)
        if req is None:
            raise click.ClickException(f"Request {ref} not found.")
        try:
            change_status(req, status, note)
        except StatusChangeError as exc:
            db.session.rollback()
            raise click.ClickException(str(exc))
        db.session.commit()
        click.echo(f"{req.display_number}: status is now {req.status.value}; the student was notified.")
