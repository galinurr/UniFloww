"""US10 Receive Notification.

Every status change of a request is written to request_status_changes and
creates a notification for the student: in the app (bell in the sidebar,
/notifications page) and by email. A failed email never blocks the change.
"needs_info" is marked as *action required*.

    GET  /api/notifications                  latest notifications + unread count
    GET  /api/notifications/unread-count     for the bell badge
    POST /api/notifications/<id>/read        mark one as read
    POST /api/notifications/read-all         mark all as read
    PATCH /api/staff/requests/<id>/status    staff/admin: {"status", "note"}

Until the staff pages exist (US13) a status can also be changed with
`flask request-status REQ-000001 in_review --note "..."`.
"""
import uuid

from flask import Blueprint, current_app, g, jsonify, request

from .auth import login_required_api
from .errors import error
from .extensions import db
from .mailer import send_mail
from .models import Notification, Request, RequestStatus, RequestStatusChange, UserRole
from .verification import now_utc

bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")
staff_bp = Blueprint("staff_requests", __name__, url_prefix="/api/staff/requests")

MAX_LIST = 50
MAX_NOTE = 1000

# allowed status changes; approved / rejected are final
TRANSITIONS = {
    RequestStatus.submitted: {RequestStatus.in_review, RequestStatus.needs_info, RequestStatus.approved,
                              RequestStatus.rejected},
    RequestStatus.in_review: {RequestStatus.needs_info, RequestStatus.approved, RequestStatus.rejected},
    RequestStatus.needs_info: {RequestStatus.in_review, RequestStatus.approved, RequestStatus.rejected},
    RequestStatus.approved: set(),
    RequestStatus.rejected: set(),
}

STATUS_TEXT = {
    RequestStatus.in_review: ("is being reviewed", "The office has started working on your request."),
    RequestStatus.needs_info: ("needs your action", "The office needs more information from you."),
    RequestStatus.approved: ("was approved", "Your request was approved."),
    RequestStatus.rejected: ("was rejected", "Your request was rejected."),
}


class StatusChangeError(ValueError):
    pass


def _office(req):
    return req.department.name if req.department else "the university"


def notify(user, req, kind, title, body, action_required=False):
    """Create an in-app notification and try to email it. Caller commits."""
    note = Notification(user_id=user.id, request_id=req.id if req else None, kind=kind, title=title[:200],
                        body=body, action_required=action_required)
    db.session.add(note)
    try:
        send_mail(user.email, f"UniFlow: {title}",
                  f"Hello, {user.full_name}!\n\n{body}\n\nOpen UniFlow → My requests to see the details.\n")
        note.emailed = True
    except Exception:  # email is best effort: the notification is still in the app
        current_app.logger.exception("Notification email to %s failed", user.email)
    return note


def record_submission(req, user):
    """First history entry + 'submitted' notification (called by US8 submit)."""
    db.session.add(RequestStatusChange(request_id=req.id, old_status=None, new_status=RequestStatus.submitted,
                                       changed_by=user.id))
    notify(user, req, "request_submitted", f"Request {req.display_number} submitted",
           f"Your request {req.display_number} (“{req.form_title}”) was submitted and sent to {_office(req)}"
           + (f" ({req.routing_reason})." if req.routing_reason else ".")
           + " You will be notified when its status changes.")


def change_status(req, new_status, note=None, actor=None):
    """Move a request to a new status, record it and notify the student. Caller commits."""
    if isinstance(new_status, str):
        try:
            new_status = RequestStatus(new_status)
        except ValueError:
            raise StatusChangeError(f"Unknown status “{new_status}”.") from None
    if new_status == req.status:
        raise StatusChangeError(f"The request is already “{new_status.value}”.")
    if new_status not in TRANSITIONS[req.status]:
        raise StatusChangeError(f"A request cannot go from “{req.status.value}” to “{new_status.value}”.")
    note = (note or "").strip() or None
    if note and len(note) > MAX_NOTE:
        raise StatusChangeError(f"The note is too long (max {MAX_NOTE} characters).")
    if new_status == RequestStatus.needs_info and not note:
        raise StatusChangeError("Write what information is needed — the student will see this note.")

    old = req.status
    req.status = new_status
    db.session.add(RequestStatusChange(request_id=req.id, old_status=old, new_status=new_status, note=note,
                                       changed_by=actor.id if actor else None))
    verb, sentence = STATUS_TEXT[new_status]
    body = f"{sentence} Request {req.display_number} (“{req.form_title}”), {_office(req)}."
    if note:
        body += f"\nMessage from the office: {note}"
    if new_status == RequestStatus.needs_info:
        body += "\nPlease contact the office or submit the missing information."
    notify(req_owner(req), req, "status_changed", f"Request {req.display_number} {verb}", body,
           action_required=new_status == RequestStatus.needs_info)
    return req


def req_owner(req):
    from .models import User
    return db.session.get(User, req.user_id)


def find_request(ref):
    """By UUID or by number ("REQ-000042" or "42")."""
    ref = str(ref or "").strip()
    try:
        return db.session.get(Request, uuid.UUID(ref))
    except ValueError:
        pass
    digits = ref.upper().removeprefix("REQ-").lstrip("0") or "0"
    if digits.isdigit():
        return Request.query.filter_by(number=int(digits)).first()
    return None


# ---------------------------------------------------------------------------
# Student API
# ---------------------------------------------------------------------------
def notification_dict(n):
    return {
        "id": n.id,
        "kind": n.kind,
        "title": n.title,
        "body": n.body,
        "action_required": n.action_required,
        "read": n.read_at is not None,
        "request_id": str(n.request_id) if n.request_id else None,
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


def unread_count(user_id):
    return Notification.query.filter_by(user_id=user_id, read_at=None).count()


@bp.get("")
@login_required_api
def list_notifications():
    rows = (Notification.query.filter_by(user_id=g.user.id)
            .order_by(Notification.created_at.desc(), Notification.id.desc()).limit(MAX_LIST).all())
    return jsonify({"notifications": [notification_dict(n) for n in rows],
                    "unread": unread_count(g.user.id)}), 200


@bp.get("/unread-count")
@login_required_api
def get_unread_count():
    return jsonify({"unread": unread_count(g.user.id)}), 200


@bp.post("/<int:note_id>/read")
@login_required_api
def mark_read(note_id):
    n = Notification.query.filter_by(id=note_id, user_id=g.user.id).first()
    if n is None:
        return error("Notification not found.", 404)
    if n.read_at is None:
        n.read_at = now_utc()
        db.session.commit()
    return jsonify({"unread": unread_count(g.user.id)}), 200


@bp.post("/read-all")
@login_required_api
def mark_all_read():
    Notification.query.filter_by(user_id=g.user.id, read_at=None).update({"read_at": now_utc()})
    db.session.commit()
    return jsonify({"unread": 0}), 200


# ---------------------------------------------------------------------------
# Staff API (the staff pages come with US13)
# ---------------------------------------------------------------------------
@staff_bp.patch("/<ref>/status")
@login_required_api
def staff_change_status(ref):
    if g.user.role not in (UserRole.staff, UserRole.admin):
        return error("Only university staff can change the status of a request.", 403)
    req = find_request(ref)
    if req is None:
        return error("Request not found.", 404)
    data = request.get_json(silent=True) or {}
    try:
        change_status(req, data.get("status"), data.get("note"), actor=g.user)
    except StatusChangeError as exc:
        db.session.rollback()
        return error(str(exc), 400)
    db.session.commit()
    return jsonify({"id": str(req.id), "number": req.display_number, "status": req.status.value}), 200
