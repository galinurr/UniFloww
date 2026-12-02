from uniflow.cli import DEV_DEFAULTS
from uniflow.knowledge import seed_knowledge
from uniflow.models import RoutingRule

from .helpers import register
from .test_us11_routing import submit_general


def role_client(app, role):
    client = app.test_client()
    email, _, password = DEV_DEFAULTS[role]
    assert client.post("/api/login", json={"email": email, "password": password}).status_code == 200
    return client


def form_token(client, url):
    assert client.get(url).status_code == 200
    with client.session_transaction() as session:
        return session["workflow_token"]


def test_admin_rule_routes_to_staff_inbox(app, auth_client, monkeypatch):
    for role in ("staff", "admin"):
        monkeypatch.setenv(f"SEED_{role.upper()}_EMAIL", DEV_DEFAULTS[role][0])
        monkeypatch.setenv(f"SEED_{role.upper()}_PASSWORD", DEV_DEFAULTS[role][2])
    assert app.test_cli_runner().invoke(args=["seed"]).exit_code == 0
    admin = role_client(app, "admin")
    staff = role_client(app, "staff")
    url = "/admin/workflows/new"
    fields = dict(token=form_token(admin, url), name="Lab access", department="IT",
                  priority="0", form_code="GENERAL", keywords="laboratory", active="on")
    assert admin.post(url, data={**fields, "form_code": "", "keywords": ""}).status_code == 400
    assert admin.post(url, data=fields).status_code == 302
    assert staff.get(url).status_code == 403
    assert auth_client.get("/staff/requests").status_code == 403

    req = submit_general(auth_client, "I need laboratory access").get_json()["request"]
    assert req["department"] == "IT Services"
    assert req["number"].encode() in staff.get("/staff/requests?department=IT").data
    assert req["number"].encode() not in staff.get("/staff/requests?department=ADM").data
    page = f"/staff/requests/{req['id']}"
    assert auth_client.get(page).status_code == 403
    token = form_token(staff, page)
    assert staff.get(req["files"][0]["download_url"]).data.startswith(b"PK")
    other = app.test_client()
    register(other, email="other@stu.sdu.edu.kz")
    assert other.get(req["files"][0]["download_url"]).status_code == 404
    response = staff.post(page, data=dict(token=token, status="needs_info", note="Send your lab ID"),
                          follow_redirects=True)
    assert response.status_code == 200 and b"Send your lab ID" in response.data
    assert auth_client.get(f"/api/requests/{req['id']}").get_json()["status"] == "needs_info"

    with app.app_context():
        rule_id = RoutingRule.query.filter_by(name="Lab access").one().id
    del fields["active"]
    assert admin.post(f"/admin/workflows/{rule_id}", data=fields).status_code == 302
    assert submit_general(auth_client, "I need laboratory access").get_json()["request"]["department"] != "IT Services"
    assert auth_client.get(f"/api/requests/{req['id']}").get_json()["department"] == "IT Services"


def test_reseeding_preserves_edited_default(app, monkeypatch):
    for role in ("admin", "staff"):
        monkeypatch.setenv(f"SEED_{role.upper()}_EMAIL", DEV_DEFAULTS[role][0])
        monkeypatch.setenv(f"SEED_{role.upper()}_PASSWORD", DEV_DEFAULTS[role][2])
    assert app.test_cli_runner().invoke(args=["seed"]).exit_code == 0
    admin = role_client(app, "admin")
    with app.app_context():
        rule_id = RoutingRule.query.filter_by(name="General: housing").one().id
    page = f"/admin/workflows/{rule_id}"
    data = dict(token=form_token(admin, page), department="ACAD", priority=2, form_code="GENERAL")
    assert admin.post(page, data=data).status_code == 302
    with app.app_context():
        seed_knowledge()
        rule = RoutingRule.query.filter_by(id=rule_id).one()
        assert (rule.department.code, rule.priority, rule.is_active) == ("ACAD", 2, False)
