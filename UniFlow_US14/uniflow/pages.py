"""HTML pages: landing, workspace, profile, forms, search, assistant, requests and history."""
from flask import Blueprint, g, redirect, render_template, request, url_for

from .auth import load_current_user, login_required_page

bp = Blueprint("pages", __name__)


@bp.get("/")
def landing():
    """Public main page. Logged-in users see a shortcut to their workspace."""
    return render_template("landing.html", user=load_current_user())


@bp.get("/app")
@login_required_page
def workspace():
    if g.user.onboarded_at is None:  # first visit after confirming the email
        return redirect(url_for("pages.welcome"))
    return render_template("index.html", user=g.user, active="documents")


@bp.get("/welcome")
@login_required_page
def welcome():
    return render_template("welcome.html", user=g.user)


@bp.get("/profile")
@login_required_page
def profile():
    return render_template("profile.html", user=g.user, active="profile")


@bp.get("/forms")
@login_required_page
def forms():
    return render_template("forms.html", user=g.user, active="forms")


@bp.get("/search")
@login_required_page
def search_page():
    """US15: smart search over regulations, forms and the user's own documents."""
    return render_template("search.html", user=g.user, active="search")


@bp.get("/assistant")
@login_required_page
def assistant():
    return render_template("assistant.html", user=g.user, active="assistant")


@bp.get("/requests")
@login_required_page
def requests_page():
    return render_template("requests.html", user=g.user, active="requests", mode="list", form_code="")


@bp.get("/requests/new")
@login_required_page
def new_request_page():
    code = (request.args.get("form") or "").strip().upper()[:40]
    return render_template("requests.html", user=g.user, active="requests", mode="new", form_code=code)


@bp.get("/history")
@login_required_page
def history_page():
    return render_template("history.html", user=g.user, active="history")


@bp.get("/notifications")
@login_required_page
def notifications_page():
    return render_template("notifications.html", user=g.user, active="notifications")
