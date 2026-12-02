"""US8 Submit a Request — API.

A request is a completed university form plus the supporting documents that
form requires (university_forms.required_documents), sent to the office of
the form. Everything, including the files, is stored in PostgreSQL.

    GET  /api/requests/requirements?form=CODE   what has to be attached
    POST /api/requests/check                    US9: check before submitting (same body)
    POST /api/requests                          submit (multipart, see below)
    GET  /api/requests                          my requests, newest first
    GET  /api/requests/<id>                     one of my requests
    GET  /api/requests/<id>/attachments/<n>     download an attached file

POST /api/requests, multipart/form-data:
    form_code        code of the form (e.g. ACAD-LEAVE)                required
    comment          note for the office, up to 1000 characters        optional
    file:form        the completed, signed form                        required
    file:<key>       one file per required document of the form        required
    file:extra       additional files (repeatable)                     optional
    doc:<slot>       instead of a file: id of a document from "My documents"

Rules: logged in as a student or applicant; every required slot filled;
PDF, DOCX, JPG or PNG with matching content; each file <= MAX_FILE_SIZE;
at most MAX_ATTACHMENTS files. Nothing is saved unless all checks pass.

US9: the completed form (PDF/DOCX) is read and every line of the template
must be filled in with a valid value; otherwise 422 with the list of issues.
US10: the submission is the first entry of the status history and creates a
notification. US11: the department is chosen by the routing rules.
"""
import io
import uuid

from flask import Blueprint, current_app, g, jsonify, request, send_file
from sqlalchemy.orm import joinedload, undefer

from ai.form_check import check_form
from ai.routing import route
from .auth import login_required_api, login_required_hybrid
from .errors import error
from .extensions import db
from .files import (ATTACHMENT_TYPES, EXT_ALIASES, UnreadableDocument, extract_text, file_extension,
                    has_valid_attachment_signature, sha256_hex)
from .knowledge import form_dict, form_labels
from .knowledge_data import DEFAULT_ROUTE
from .models import (SELF_REGISTER_ROLES, Department, Document, Request, RequestAttachment, RequestStatus,
                     RoutingRule, UniversityForm, UserRole)
from .notifications import record_submission

bp = Blueprint("requests", __name__, url_prefix="/api/requests")

FORM_SLOT = "form"
EXTRA_SLOT = "extra"
FORM_SLOT_LABEL = "Completed and signed form"
EXTRA_LABEL = "Additional document"
MAX_ATTACHMENTS = 10
MAX_COMMENT = 1000

STATUS_LABELS = {
    RequestStatus.submitted: "Submitted",
    RequestStatus.in_review: "In review",
    RequestStatus.needs_info: "Needs information",
    RequestStatus.approved: "Approved",
    RequestStatus.rejected: "Rejected",
}

ROLE_MSG = "Only students and applicants can submit requests."
NO_FORM_MSG = "Choose the form you are submitting."
UNKNOWN_FORM_MSG = "This form does not exist or is no longer accepted."
TYPE_MSG = "“{name}”: unsupported file type. Attach a PDF, DOCX, JPG or PNG file."


class SubmissionError(Exception):
    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.message, self.status, self.extra = message, status, extra


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------
def _iso(dt):
    return dt.isoformat() if dt else None


def slots_for(form):
    """Required slots of a form: the completed form first, then its documents."""
    slots = [{"key": FORM_SLOT, "label": FORM_SLOT_LABEL, "required": True}]
    slots += [{"key": d["key"], "label": d["label"], "required": True} for d in form.required_documents or []]
    return slots


def brief(req):
    return {
        "id": str(req.id),
        "number": req.display_number,
        "form_code": req.form_code,
        "form_title": req.form_title,
        "department": req.department.name if req.department else None,
        "status": req.status.value,
        "status_label": STATUS_LABELS[req.status],
        "action_required": req.status == RequestStatus.needs_info,
        "attachments": len(req.attachments),
        "submitted_at": _iso(req.submitted_at),
    }


def detail(req):
    data = brief(req)
    data.update({
        "comment": req.comment,
        "routing": {"department": req.department.name if req.department else None,
                    "reason": req.routing_reason,
                    "rule": req.routing_rule.name if req.routing_rule else None},
        "history": [{"status": h.new_status.value, "status_label": STATUS_LABELS[h.new_status],
                     "note": h.note, "at": _iso(h.created_at)} for h in req.history],
        "updated_at": _iso(req.updated_at),
        "files": [{
            "id": a.id,
            "slot": a.slot,
            "label": a.label,
            "filename": a.original_filename,
            "file_type": a.file_ext.upper(),
            "size": a.size_bytes,
            "from_my_documents": a.source_document_id is not None,
            "download_url": f"/api/requests/{req.id}/attachments/{a.id}",
        } for a in req.attachments],
    })
    return data


def confirmation(req, decision=None):
    office = f" to the {req.department.name}" if req.department else ""
    if decision and decision.get("matched"):
        office += f" ({decision['reason']})"
    return (f"Your request {req.display_number} (“{req.form_title}”) has been submitted{office}. "
            f"You can follow its status in My requests.")


# ---------------------------------------------------------------------------
# US9: completeness check, US11: routing
# ---------------------------------------------------------------------------
def completed_form_text(items):
    """Text of the completed form, or None (photo, scan, unreadable)."""
    for slot, _, info in items:
        if slot == FORM_SLOT and info["file_ext"] in ("pdf", "docx"):
            try:
                return extract_text(info["data"], info["file_ext"])
            except UnreadableDocument:
                return None
    return None


def run_check(form, items, missing):
    """All problems at once: missing documents, then the form's own fields."""
    text = completed_form_text(items)
    issues = [{"type": "missing_document", "slot": m["key"], "field": None,
               "message": f"Attach: {m['label']}."} for m in missing]
    result = {"readable": False, "recognized": False, "fields": {}, "issues": [], "warnings": []}
    if any(slot == FORM_SLOT for slot, _, _ in items):
        known = [code for (code,) in db.session.query(UniversityForm.code).all()]
        spec = {"code": form.code, "title": form.title, "labels": form_labels(form)}
        result = check_form(text, spec, known, g.user.full_name)
    issues += [dict(i, slot=FORM_SLOT) for i in result["issues"]]
    return {"ready": not issues, "issues": issues, "warnings": result["warnings"],
            "fields": result["fields"], "form_readable": result["readable"],
            "form_recognized": result["recognized"]}, text


def choose_department(form, text):
    rules = [r.as_rule() for r in RoutingRule.query.filter_by(is_active=True).all()]
    spec = {"code": form.code, "category": form.category,
            "department": form.department.code if form.department else None}
    decision = route(spec, text, rules, DEFAULT_ROUTE)
    dep = Department.query.filter_by(code=decision["department"]).first()
    return dep, decision


def routing_text(form, comment, form_text, check_result):
    """What the request is about: the comment and the form's own answers.
    The common header (name, email, phone…) is left out so that, for example,
    the word "Email" never sends a request to IT Services."""
    if check_result.get("form_recognized"):
        own = set(form.fields or [])
        answers = [v for lab, v in check_result["fields"].items() if lab in own and v]
    else:
        answers = [form_text] if form_text else []
    return "\n".join(t for t in [comment] + answers if t)


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def active_form_by_code(code):
    if not code:
        return None
    return UniversityForm.query.filter_by(code=code.strip().upper(), is_active=True).first()


def read_upload(storage, label):
    """Validate one uploaded file; return a dict for RequestAttachment."""
    name = (storage.filename or "").strip()
    ext = EXT_ALIASES.get(file_extension(name), file_extension(name))
    if ext not in ATTACHMENT_TYPES:
        raise SubmissionError(TYPE_MSG.format(name=name), slot_label=label)
    data = storage.read()
    if not data:
        raise SubmissionError(f"“{name}” is empty.", slot_label=label)
    limit = current_app.config["MAX_FILE_SIZE"]
    if len(data) > limit:
        raise SubmissionError(f"“{name}” exceeds the maximum size of {limit // (1024 * 1024)} MB.", 413)
    if not has_valid_attachment_signature(data, ext):
        raise SubmissionError(f"“{name}”: the content is not a real {ext.upper()} file.", slot_label=label)
    return {"original_filename": name[:255], "file_ext": ext, "mime_type": ATTACHMENT_TYPES[ext],
            "data": data, "source_document_id": None}


def read_my_document(doc_id, label):
    """Attach a document the user uploaded earlier (US2), copying its bytes."""
    try:
        key = uuid.UUID(str(doc_id).strip())
    except ValueError:
        key = None
    doc = (Document.query.options(undefer(Document.file_data)).filter_by(id=key, user_id=g.user.id).first()
           if key else None)
    if doc is None:
        raise SubmissionError(f"{label}: the selected document was not found in My documents.")
    return {"original_filename": doc.original_filename, "file_ext": doc.file_ext, "mime_type": doc.mime_type,
            "data": doc.file_data, "source_document_id": doc.id}


def collect_attachments(form):
    """Read every file:/doc: field. Returns ([(slot, label, info)], missing_slots)."""
    required = {s["key"]: s["label"] for s in slots_for(form)}
    allowed = set(required) | {EXTRA_SLOT}

    names = {k.split(":", 1)[1] for k in list(request.files) + list(request.form)
             if k.startswith(("file:", "doc:"))}
    unknown = sorted(n for n in names if n not in allowed)
    if unknown:
        raise SubmissionError(f"Unknown attachment slot: {', '.join(unknown)}.")

    items = []
    for slot, label in required.items():
        uploads = [f for f in request.files.getlist(f"file:{slot}") if f and f.filename]
        doc_id = (request.form.get(f"doc:{slot}") or "").strip()
        if len(uploads) > 1 or (uploads and doc_id):
            raise SubmissionError(f"{label}: attach exactly one file.")
        if uploads:
            items.append((slot, label, read_upload(uploads[0], label)))
        elif doc_id:
            items.append((slot, label, read_my_document(doc_id, label)))

    for f in request.files.getlist(f"file:{EXTRA_SLOT}"):
        if f and f.filename:
            items.append((EXTRA_SLOT, EXTRA_LABEL, read_upload(f, EXTRA_LABEL)))
    for doc_id in request.form.getlist(f"doc:{EXTRA_SLOT}"):
        if doc_id.strip():
            items.append((EXTRA_SLOT, EXTRA_LABEL, read_my_document(doc_id, EXTRA_LABEL)))

    filled = {slot for slot, _, _ in items}
    missing = [{"key": k, "label": v} for k, v in required.items() if k not in filled]
    return items, missing


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@bp.get("/requirements")
@login_required_api
def requirements():
    form = active_form_by_code(request.args.get("form"))
    if form is None:
        return error(UNKNOWN_FORM_MSG if request.args.get("form") else NO_FORM_MSG, 404)
    return jsonify({
        "form": form_dict(form),
        "slots": slots_for(form),
        "accepted_types": ["PDF", "DOCX", "JPG", "PNG"],
        "max_file_mb": current_app.config["MAX_FILE_SIZE"] // (1024 * 1024),
        "max_files": MAX_ATTACHMENTS,
    }), 200


def _parse_submission():
    """Shared by check and submit. Returns (form, comment, items, missing) or a response."""
    form_code = (request.form.get("form_code") or "").strip()
    if not form_code:
        return error(NO_FORM_MSG, 400)
    form = active_form_by_code(form_code)
    if form is None:
        return error(UNKNOWN_FORM_MSG, 400)
    comment = (request.form.get("comment") or "").strip()
    if len(comment) > MAX_COMMENT:
        return error(f"The comment is too long (max {MAX_COMMENT} characters).", 400)
    try:
        items, missing = collect_attachments(form)
    except SubmissionError as exc:
        return jsonify({"error": exc.message, **exc.extra}), exc.status
    if len(items) > MAX_ATTACHMENTS:
        return error(f"Too many files: at most {MAX_ATTACHMENTS} per request.", 400)
    return form, comment, items, missing


@bp.post("/check")
@login_required_api
def check():
    """US9: report everything that is missing or wrong, without saving."""
    request.max_content_length = current_app.config["MAX_REQUEST_SIZE"]
    parsed = _parse_submission()
    if not isinstance(parsed, tuple) or len(parsed) != 4:
        return parsed
    form, comment, items, missing = parsed
    result, text = run_check(form, items, missing)
    dep, decision = choose_department(form, routing_text(form, comment, text, result))
    result["route"] = {"department": dep.name if dep else None, "reason": decision["reason"]}
    return jsonify(result), 200


@bp.post("")
@login_required_api
def submit():
    if g.user.role.value not in SELF_REGISTER_ROLES:
        return error(ROLE_MSG, 403)
    # Several files per request: allow a larger body than a single upload.
    request.max_content_length = current_app.config["MAX_REQUEST_SIZE"]

    parsed = _parse_submission()
    if not isinstance(parsed, tuple) or len(parsed) != 4:
        return parsed
    form, comment, items, missing = parsed
    if missing:
        labels = ", ".join(m["label"] for m in missing)
        return jsonify({"error": f"Attach all required documents before submitting. Missing: {labels}.",
                        "missing": missing}), 400

    # US9: the completed form must have every required line filled in correctly
    result, text = run_check(form, items, missing)
    if result["issues"]:
        return jsonify({"error": "Some required information in the form is missing or wrong. "
                                 "Correct the form and attach it again.",
                        "issues": result["issues"], "warnings": result["warnings"]}), 422

    # US11: choose the department automatically
    dep, decision = choose_department(form, routing_text(form, comment, text, result))
    req = Request(user_id=g.user.id, form_id=form.id, form_code=form.code, form_title=form.title,
                  department_id=dep.id if dep else None,
                  routing_rule_id=decision["rule"]["id"] if decision["rule"] else None,
                  routing_reason=decision["reason"][:300], status=RequestStatus.submitted,
                  comment=comment or None)
    for slot, label, info in items:
        req.attachments.append(RequestAttachment(
            slot=slot, label=label[:200], original_filename=info["original_filename"],
            mime_type=info["mime_type"], file_ext=info["file_ext"], size_bytes=len(info["data"]),
            sha256=sha256_hex(info["data"]), file_data=info["data"],
            source_document_id=info["source_document_id"]))
    db.session.add(req)
    db.session.flush()
    record_submission(req, g.user)  # US10
    db.session.commit()

    return jsonify({"message": confirmation(req, decision), "request": detail(req),
                    "warnings": result["warnings"]}), 201


def own_requests_query():
    return (Request.query.filter_by(user_id=g.user.id)
            .options(joinedload(Request.department), joinedload(Request.attachments)))


def get_own_request(req_id):
    try:
        key = uuid.UUID(str(req_id))
    except ValueError:
        return None
    return own_requests_query().filter(Request.id == key).first()


@bp.get("")
@login_required_api
def list_requests():
    rows = own_requests_query().order_by(Request.submitted_at.desc(), Request.number.desc()).all()
    return jsonify({"requests": [brief(r) for r in rows]}), 200


@bp.get("/<req_id>")
@login_required_api
def get_request(req_id):
    req = get_own_request(req_id)
    if req is None:
        return error("Request not found.", 404)
    return jsonify(detail(req)), 200


@bp.get("/<req_id>/attachments/<int:att_id>")
@login_required_hybrid
def download_attachment(req_id, att_id):
    if g.user.role in (UserRole.staff, UserRole.admin):
        try:
            req = db.session.get(Request, uuid.UUID(req_id))
        except ValueError:
            req = None
    else:
        req = get_own_request(req_id)
    if req is None:
        return error("Request not found.", 404)
    att = (RequestAttachment.query.options(undefer(RequestAttachment.file_data))
           .filter_by(id=att_id, request_id=req.id).first())
    if att is None:
        return error("Attachment not found.", 404)
    resp = send_file(io.BytesIO(att.file_data), mimetype=att.mime_type, download_name=att.original_filename,
                     as_attachment=True, max_age=0)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


def requests_summary(user_id, limit=3):
    """For the profile page: count by status and the latest requests."""
    rows = (Request.query.filter_by(user_id=user_id)
            .options(joinedload(Request.department), joinedload(Request.attachments))
            .order_by(Request.submitted_at.desc(), Request.number.desc()).all())
    by_status = {}
    for r in rows:
        by_status[r.status.value] = by_status.get(r.status.value, 0) + 1
    return {"total": len(rows), "by_status": by_status, "recent": [brief(r) for r in rows[:limit]]}
