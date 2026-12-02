"""US12: a single, private timeline of previous requests and uploaded documents.

No new persistence is needed: this endpoint reads the US2 and US8 records.
Each query is scoped to the authenticated user *before* search or filtering.
The individual detail/download endpoints remain the existing owner-checked ones.
"""
from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request
from sqlalchemy.orm import joinedload

from .auth import login_required_api
from .documents import brief as document_brief
from .errors import error
from .models import Document, DocumentStatus, Request, RequestStatus
from .submissions import brief as request_brief

bp = Blueprint("history", __name__, url_prefix="/api/history")

VALID_KINDS = {"all", "request", "document"}
VALID_STATUSES = {state.value for state in RequestStatus} | {state.value for state in DocumentStatus}
VALID_SORTS = {"newest", "oldest"}


def history_item(kind, record):
    """Return only list-level metadata, never document text, file bytes or notes."""
    if kind == "request":
        data = request_brief(record)
        data.update({"kind": "request", "title": record.form_title,
                     "at": data["submitted_at"], "detail_url": f"/api/requests/{record.id}"})
    else:
        data = document_brief(record)
        data.update({"kind": "document", "title": record.original_filename,
                     "at": data["uploaded_at"], "detail_url": f"/api/documents/{record.id}",
                     "file_url": f"/api/documents/{record.id}/file"})
    return data


def _matches(item, term):
    if not term:
        return True
    if item["kind"] == "request":
        fields = (item["number"], item["form_title"], item["form_code"], item["department"])
    else:
        fields = (item["filename"], item["doc_type_label"], item["doc_type"], item["file_type"])
    return any(term in str(value).casefold() for value in fields if value)


def _date_key(item):
    at = item.get("at")
    return (datetime.fromisoformat(at) if at else datetime.min.replace(tzinfo=timezone.utc), item["id"])


@bp.get("")
@login_required_api
def list_history():
    kind = (request.args.get("kind") or "all").strip().lower()
    status = (request.args.get("status") or "").strip().lower()
    sort = (request.args.get("sort") or "newest").strip().lower()
    term = (request.args.get("q") or "").strip().casefold()
    if kind not in VALID_KINDS:
        return error("Unknown history kind. Use all, request or document.", 400)
    if status and status not in VALID_STATUSES:
        return error("Unknown history status.", 400)
    if sort not in VALID_SORTS:
        return error("Unknown sort order. Use newest or oldest.", 400)
    if len(term) > 200:
        return error("Search term is too long (max 200 characters).", 400)

    # Critically, ownership is checked at query level (not in JavaScript).
    requests = (Request.query.filter_by(user_id=g.user.id)
                .options(joinedload(Request.department), joinedload(Request.attachments)).all())
    documents = (Document.query.filter_by(user_id=g.user.id)
                 .options(joinedload(Document.classification)).all())

    counts = {"requests": len(requests), "documents": len(documents)}
    counts["total"] = counts["requests"] + counts["documents"]
    entries = []
    if kind in ("all", "request"):
        entries.extend(history_item("request", r) for r in requests)
    if kind in ("all", "document"):
        entries.extend(history_item("document", d) for d in documents)
    if status:
        entries = [e for e in entries if e["status"] == status]
    if term:
        entries = [e for e in entries if _matches(e, term)]
    entries.sort(key=_date_key, reverse=(sort == "newest"))
    response = jsonify({"items": entries, "total": len(entries), "counts": counts})
    response.headers["Cache-Control"] = "private, no-store"
    return response, 200
