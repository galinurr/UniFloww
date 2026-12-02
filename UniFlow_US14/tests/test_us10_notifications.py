"""US10 Receive Notification (PostgreSQL).

As a student or applicant, I want to receive notifications when my request
status changes so that I know when I need to take action.
Precondition: the request has been successfully submitted.
"""
import io

import pytest
from werkzeug.security import generate_password_hash

from uniflow.cli import seed_departments
from uniflow.extensions import db
from uniflow.knowledge import seed_knowledge
from uniflow.models import Notification, Request, RequestStatus, RequestStatusChange, User, UserRole
from uniflow.notifications import StatusChangeError, change_status, find_request
from uniflow.verification import now_utc

from .filled_forms import filled_form
from .helpers import register


@pytest.fixture
def knowledge(app):
    with app.app_context():
        seed_departments()
        seed_knowledge()


def submit_cert(client):
    data = {"form_code": "CERT-STUDY", "file:form": (io.BytesIO(filled_form("CERT-STUDY")), "cert.docx")}
    resp = client.post("/api/requests", data=data, content_type="multipart/form-data")
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["request"]


def set_status(app, req_id, status, note=None):
    with app.app_context():
        req = find_request(req_id)
        change_status(req, status, note)
        db.session.commit()


def staff_client(app):
    with app.app_context():
        db.session.add(User(full_name="Registrar", email="staff@uniflow.edu", role=UserRole.staff,
                            password_hash=generate_password_hash("staff-pass-123"), email_verified_at=now_utc(),
                            onboarded_at=now_utc()))
        db.session.commit()
    c = app.test_client()
    assert c.post("/api/login", json={"email": "staff@uniflow.edu", "password": "staff-pass-123"}).status_code == 200
    return c


def outbox_for(app, email):
    return [m for m in app.extensions.get("mail_outbox", []) if m["to"] == email and "code" not in m]


# ---------------------------------------------------------------------------
# Submission is the first notification
# ---------------------------------------------------------------------------
def test_submission_creates_notification_history_and_email(app, auth_client, knowledge):
    req = submit_cert(auth_client)
    body = auth_client.get("/api/notifications").get_json()
    assert body["unread"] == 1
    n = body["notifications"][0]
    assert n["kind"] == "request_submitted" and n["title"] == f"Request {req['number']} submitted"
    assert "Registrar's Office" in n["body"] and n["request_id"] == req["id"]
    assert outbox_for(app, "aigerim@stu.sdu.edu.kz")[0]["subject"] == f"UniFlow: Request {req['number']} submitted"
    detail = auth_client.get(f"/api/requests/{req['id']}").get_json()
    assert [h["status"] for h in detail["history"]] == ["submitted"]


# ---------------------------------------------------------------------------
# Status changes
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("status, words", [("in_review", "is being reviewed"), ("approved", "was approved"),
                                           ("rejected", "was rejected")])
def test_status_change_notifies_the_student(app, auth_client, knowledge, status, words):
    req = submit_cert(auth_client)
    set_status(app, req["id"], status, note="Ready on Friday" if status == "approved" else None)
    n = auth_client.get("/api/notifications").get_json()["notifications"][0]
    assert n["kind"] == "status_changed" and words in n["title"] and not n["action_required"]
    if status == "approved":
        assert "Message from the office: Ready on Friday" in n["body"]
    assert auth_client.get(f"/api/requests/{req['id']}").get_json()["status"] == status
    assert len(outbox_for(app, "aigerim@stu.sdu.edu.kz")) == 2


def test_needs_info_is_marked_action_required(app, auth_client, knowledge):
    req = submit_cert(auth_client)
    set_status(app, req["id"], "needs_info", note="Write where the certificate will be presented.")
    n = auth_client.get("/api/notifications").get_json()["notifications"][0]
    assert n["action_required"] is True and "needs your action" in n["title"]
    assert "Write where the certificate will be presented." in n["body"]
    listed = auth_client.get("/api/requests").get_json()["requests"][0]
    assert listed["action_required"] is True and listed["status_label"] == "Needs information"


def test_needs_info_requires_a_note(app, auth_client, knowledge):
    req = submit_cert(auth_client)
    with app.app_context():
        with pytest.raises(StatusChangeError, match="Write what information is needed"):
            change_status(find_request(req["id"]), "needs_info")


@pytest.mark.parametrize("path", [["approved", "in_review"], ["rejected", "approved"], ["in_review", "in_review"]])
def test_invalid_transitions_are_refused(app, auth_client, knowledge, path):
    req = submit_cert(auth_client)
    set_status(app, req["id"], path[0])
    with app.app_context():
        with pytest.raises(StatusChangeError):
            change_status(find_request(req["id"]), path[1])
        db.session.rollback()


def test_unknown_status_is_refused(app, auth_client, knowledge):
    req = submit_cert(auth_client)
    with app.app_context():
        with pytest.raises(StatusChangeError, match="Unknown status"):
            change_status(find_request(req["id"]), "lost")


def test_full_history_is_recorded(app, auth_client, knowledge):
    req = submit_cert(auth_client)
    set_status(app, req["id"], "in_review")
    set_status(app, req["id"], "needs_info", note="Add the purpose")
    set_status(app, req["id"], "in_review")
    set_status(app, req["id"], "approved")
    history = auth_client.get(f"/api/requests/{req['id']}").get_json()["history"]
    assert [h["status"] for h in history] == ["submitted", "in_review", "needs_info", "in_review", "approved"]
    assert history[2]["note"] == "Add the purpose"
    assert auth_client.get("/api/notifications").get_json()["unread"] == 5


def test_failed_email_does_not_block_the_notification(app, auth_client, knowledge, monkeypatch):
    req = submit_cert(auth_client)
    import uniflow.notifications as notifications

    def broken(*a, **k):
        raise RuntimeError("SMTP down")
    monkeypatch.setattr(notifications, "send_mail", broken)
    set_status(app, req["id"], "in_review")
    with app.app_context():
        latest = Notification.query.order_by(Notification.id.desc()).first()
        assert latest.kind == "status_changed" and latest.emailed is False
        assert find_request(req["id"]).status == RequestStatus.in_review


# ---------------------------------------------------------------------------
# Reading notifications
# ---------------------------------------------------------------------------
def test_mark_read_and_read_all(app, auth_client, knowledge):
    req = submit_cert(auth_client)
    set_status(app, req["id"], "in_review")
    notes = auth_client.get("/api/notifications").get_json()["notifications"]
    assert auth_client.get("/api/notifications/unread-count").get_json() == {"unread": 2}
    assert auth_client.post(f"/api/notifications/{notes[0]['id']}/read").get_json() == {"unread": 1}
    assert auth_client.post("/api/notifications/read-all").get_json() == {"unread": 0}
    assert all(n["read"] for n in auth_client.get("/api/notifications").get_json()["notifications"])


def test_notifications_are_private(app, auth_client, knowledge):
    submit_cert(auth_client)
    note_id = auth_client.get("/api/notifications").get_json()["notifications"][0]["id"]
    other = app.test_client()
    register(other, email="other@stu.sdu.edu.kz")
    assert other.get("/api/notifications").get_json() == {"notifications": [], "unread": 0}
    assert other.post(f"/api/notifications/{note_id}/read").status_code == 404


def test_notifications_require_login(client):
    assert client.get("/api/notifications").status_code == 401


def test_notifications_page_and_badge(auth_client, knowledge):
    html = auth_client.get("/notifications").get_data(as_text=True)
    assert 'id="notif-list"' in html and 'id="notif-badge"' in html


# ---------------------------------------------------------------------------
# Who can change a status
# ---------------------------------------------------------------------------
def test_staff_api_changes_status_and_notifies(app, auth_client, knowledge):
    req = submit_cert(auth_client)
    staff = staff_client(app)
    resp = staff.patch(f"/api/staff/requests/{req['number']}/status",
                       json={"status": "needs_info", "note": "Bring your student ID"})
    assert resp.status_code == 200 and resp.get_json()["status"] == "needs_info"
    with app.app_context():
        change = RequestStatusChange.query.order_by(RequestStatusChange.id.desc()).first()
        assert change.author.email == "staff@uniflow.edu"
    assert auth_client.get("/api/notifications").get_json()["notifications"][0]["action_required"]


def test_staff_api_rejects_bad_requests(app, auth_client, knowledge):
    req = submit_cert(auth_client)
    staff = staff_client(app)
    assert staff.patch("/api/staff/requests/REQ-999999/status", json={"status": "approved"}).status_code == 404
    assert staff.patch(f"/api/staff/requests/{req['id']}/status", json={"status": "lost"}).status_code == 400


def test_student_cannot_change_status(auth_client, knowledge):
    req = submit_cert(auth_client)
    resp = auth_client.patch(f"/api/staff/requests/{req['id']}/status", json={"status": "approved"})
    assert resp.status_code == 403


def test_cli_changes_status(app, auth_client, knowledge):
    req = submit_cert(auth_client)
    result = app.test_cli_runner().invoke(args=["request-status", req["number"], "in_review"])
    assert result.exit_code == 0 and "student was notified" in result.output
    assert auth_client.get(f"/api/requests/{req['id']}").get_json()["status"] == "in_review"
    bad = app.test_cli_runner().invoke(args=["request-status", req["number"], "needs_info"])
    assert bad.exit_code != 0


def test_deleting_a_request_owner_removes_notifications(app, auth_client, knowledge):
    submit_cert(auth_client)
    with app.app_context():
        db.session.delete(User.query.filter_by(role=UserRole.student).one())
        db.session.commit()
        assert Notification.query.count() == 0 and Request.query.count() == 0
