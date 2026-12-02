"""US14 Manage Document Workflow — one test per row of the US14QATest sheet.

As an administrator, I want to configure document routing rules so that
requests are automatically assigned to the appropriate university department.

Scenario 1  Administrator creates a routing rule
Scenario 2  Administrator updates an existing routing rule
Scenario 3  Routing rule contains missing information
Rules       only administrators manage rules; every rule has a valid request type
            and department; existing rules can be updated; invalid or incomplete
            rules are never saved.
"""
import pytest

from uniflow.cli import DEV_DEFAULTS
from uniflow.knowledge import seed_knowledge
from uniflow.models import RoutingRule

from .test_us13_us14_workflows import form_token, role_client

NEW = "/admin/workflows/new"


@pytest.fixture
def admin(app, monkeypatch):
    for role in ("staff", "admin"):
        monkeypatch.setenv(f"SEED_{role.upper()}_EMAIL", DEV_DEFAULTS[role][0])
        monkeypatch.setenv(f"SEED_{role.upper()}_PASSWORD", DEV_DEFAULTS[role][2])
    assert app.test_cli_runner().invoke(args=["seed"]).exit_code == 0
    return role_client(app, "admin")


def rule_count(app, name=None):
    with app.app_context():
        query = RoutingRule.query
        return (query.filter_by(name=name) if name else query).count()


def valid(admin, **overrides):
    data = dict(token=form_token(admin, NEW), name="Scholarship questions", department="ACAD",
                priority="10", form_code="DISCOUNT", category="", keywords="", active="on")
    data.update(overrides)
    return {k: v for k, v in data.items() if v is not None}


# Scenario 1 ------------------------------------------------------------------------
def test_admin_creates_a_valid_routing_rule(app, admin):
    before = rule_count(app)
    resp = admin.post(NEW, data=valid(admin))
    assert resp.status_code == 302 and resp.headers["Location"].endswith("/admin/workflows")
    assert rule_count(app) == before + 1
    with app.app_context():
        rule = RoutingRule.query.filter_by(name="Scholarship questions").one()
        assert (rule.department.code, rule.form_code, rule.priority, rule.is_active) == ("ACAD", "DISCOUNT", 10, True)
    assert b"Scholarship questions" in admin.get("/admin/workflows").data


@pytest.mark.parametrize("extra", [dict(form_code="", category="finance"),
                                   dict(form_code="", keywords="stipend, grant")])
def test_a_category_or_keywords_are_valid_request_types_too(app, admin, extra):
    assert admin.post(NEW, data=valid(admin, **extra)).status_code == 302
    assert rule_count(app, "Scholarship questions") == 1


# Scenario 2 ------------------------------------------------------------------------
def test_admin_updates_the_department_of_an_existing_rule(app, admin):
    with app.app_context():
        rule = RoutingRule.query.filter_by(name="Form: DORM").one()
        rule_id, before = rule.id, rule.department.code
    page = f"/admin/workflows/{rule_id}"
    assert admin.get(page).status_code == 200
    target = "FIN" if before != "FIN" else "ACAD"
    data = dict(token=form_token(admin, page), department=target, priority="5", form_code="DORM", active="on")
    assert admin.post(page, data=data).status_code == 302
    with app.app_context():
        rule = db_rule(rule_id)
        assert (rule.department.code, rule.priority, rule.form_code) == (target, 5, "DORM")


def db_rule(rule_id):
    from uniflow.extensions import db
    return db.session.get(RoutingRule, rule_id)


# Scenario 3 + "invalid or incomplete rules must not be saved" ------------------------
@pytest.mark.parametrize("overrides, message", [
    (dict(form_code="", category="", keywords=""), "Choose a form, a category, or enter a keyword"),   # no request type
    (dict(department=""), "Choose an existing department"),                                            # no department
    (dict(department="NOPE"), "Choose an existing department"),
    (dict(form_code="NO-SUCH-FORM"), "Choose an active form"),
    (dict(form_code="", category="nonsense", keywords=""), "Choose an existing category"),
    (dict(name=""), "rule name"),
    (dict(name="x" * 121), "rule name"),
    (dict(priority="soon"), "priority"),
    (dict(priority="-1"), "priority"),
])
def test_incomplete_or_invalid_rule_is_not_saved_and_the_problem_is_named(app, admin, overrides, message):
    before = rule_count(app)
    resp = admin.post(NEW, data=valid(admin, **overrides))
    assert resp.status_code == 400
    assert message in resp.get_data(as_text=True)
    assert rule_count(app) == before


def test_updating_with_missing_information_keeps_the_old_rule(app, admin):
    with app.app_context():
        rule = RoutingRule.query.filter_by(name="Form: DORM").one()
        rule_id, department = rule.id, rule.department.code
    page = f"/admin/workflows/{rule_id}"
    data = dict(token=form_token(admin, page), department="", priority="1", form_code="DORM", active="on")
    resp = admin.post(page, data=data)
    assert resp.status_code == 400 and "Choose an existing department" in resp.get_data(as_text=True)
    with app.app_context():
        assert db_rule(rule_id).department.code == department


def test_duplicate_rule_name_is_reported_not_saved(app, admin):
    assert admin.post(NEW, data=valid(admin)).status_code == 302
    resp = admin.post(NEW, data=valid(admin))
    assert resp.status_code == 400 and "already exists" in resp.get_data(as_text=True)
    assert rule_count(app, "Scholarship questions") == 1


# Rule: only administrators -------------------------------------------------------------
def test_only_administrators_can_manage_rules(app, admin, auth_client):
    staff = role_client(app, "staff")
    before = rule_count(app)
    for who in (staff, auth_client):                       # staff member and student
        assert who.get("/admin/workflows").status_code == 403
        assert who.get(NEW).status_code == 403
        assert who.post(NEW, data=valid(admin, token="whatever")).status_code in (400, 403)
    assert app.test_client().get("/admin/workflows").status_code == 302       # anonymous -> login
    assert rule_count(app) == before


def test_post_without_the_form_token_is_refused(app, admin):
    before = rule_count(app)
    form_token(admin, NEW)
    assert admin.post(NEW, data=valid(admin, token="forged")).status_code == 400
    assert rule_count(app) == before
