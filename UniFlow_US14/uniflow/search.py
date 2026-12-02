"""US15 Semantic Search Across Documents and Regulations — API.

    GET /api/search?q=...[&type=all|form|regulation|document][&limit=20]

One search box over three kinds of content:

* forms        - the public catalogue of university forms;
* regulations  - the public procedures knowledge base (rules, steps, documents);
* documents    - the documents the *current user* uploaded (never anyone else's).

The engine (`ai/semantic.py`) matches by meaning, so "how do I extend my study
deadline" finds the academic leave, retake and payment plan even though none of
those pages contains the word "extend". Results are ranked by relevance and carry
an excerpt of the matching text with the matching words marked.

Errors: 401 not logged in, 400 empty / too long query or unknown type.
A query without results is a normal 200 answer with a message.
"""
from flask import Blueprint, g, jsonify, request
from sqlalchemy.orm import joinedload, undefer

from ai import semantic
from .auth import login_required_api
from .documents import TYPE_LABELS
from .errors import error
from .extensions import db
from .knowledge import active_faq, active_forms, category_label, form_dict
from .knowledge_data import CATEGORIES
from .models import Document

bp = Blueprint("search", __name__, url_prefix="/api/search")

TYPES = ("form", "regulation", "document")
DEFAULT_LIMIT = 20
MAX_LIMIT = 50
MAX_DOCUMENTS = 300

EMPTY_QUERY_MSG = "Please enter a query to search, for example “how do I extend my study deadline”."
VAGUE_QUERY_MSG = "Add a few more words about what you are looking for, for example “pay tuition in parts”."


def not_found_message(query):
    return (f"No results found for “{query}”. Try different words, a shorter question, or browse "
            "the forms catalogue.")


# ---------------------------------------------------------------------------
# Index of what the current user may see
# ---------------------------------------------------------------------------
def form_item(form):
    """Plain dict for the engine; the ORM object stays under 'obj'."""
    return {"code": form.code, "title": form.title, "description": form.description,
            "category": category_label(form.category), "keywords": form.keywords or [],
            "fields": form.fields or [], "required_documents": form.required_documents or [],
            "obj": form}


def regulation_item(entry):
    return {"code": entry.code, "question": entry.question, "answer": entry.answer,
            "category": category_label(entry.category), "keywords": entry.keywords or [],
            "steps": entry.steps or [], "documents": entry.documents or [], "obj": entry}


def user_documents(user):
    """Only the current user's documents (US15: own documents, nobody else's)."""
    rows = (Document.query.filter_by(user_id=user.id)
            .options(undefer(Document.extracted_text), joinedload(Document.classification))
            .order_by(Document.uploaded_at.desc()).limit(MAX_DOCUMENTS).all())
    out = []
    for doc in rows:
        label = TYPE_LABELS.get(doc.classification.doc_type) if doc.classification else None
        if label and label.lower() == "other":
            label = None
        out.append({"id": str(doc.id), "filename": doc.original_filename, "text": doc.extracted_text or "",
                    "file_type": doc.file_ext.upper(), "doc_type_label": label,
                    "uploaded_at": doc.uploaded_at.isoformat() if doc.uploaded_at else None})
    return out


def build_index(user):
    entries = [semantic.form_entry(form_item(f)) for f in active_forms()]
    entries += [semantic.regulation_entry(regulation_item(e)) for e in active_faq()]
    for doc in user_documents(user):
        entries.extend(semantic.document_entries(doc))
    return semantic.Index(entries)


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------
def related_forms(entry_obj, forms_by_code):
    out = []
    for code in entry_obj.form_codes or []:
        form = forms_by_code.get(code)
        if form:
            out.append({"code": form.code, "title": form.title, "submit_url": f"/requests/new?form={form.code}",
                        "file_url": f"/api/forms/{form.id}/file" if form.file_name else None})
    return out


def result_dict(hit, forms_by_code):
    entry = hit["entry"]
    item = entry.item
    base = {
        "type": entry.kind,
        "relevance": hit["relevance"],
        "match": hit["match"],                       # exact | related
        "matched_words": hit["matched"],
        "why": hit["why"],                           # concepts the item shares with the query
        "excerpt": hit["excerpt"],
        "excerpt_parts": hit["parts"],
    }
    if entry.kind == "form":
        form = form_dict(item["obj"])
        base.update(id=form["id"], code=form["code"], title=form["title"],
                    subtitle=" · ".join(x for x in (form["category_label"], form["department"]) if x),
                    category_label=form["category_label"], department=form["department"],
                    file_url=form["file_url"], file_name=form["file_name"], submit_url=form["submit_url"],
                    url=form["url"], required_documents=[d.get("label") for d in form["required_documents"]])
    elif entry.kind == "regulation":
        obj = item["obj"]
        base.update(id=obj.id, code=obj.code, title=obj.question, subtitle=category_label(obj.category),
                    category_label=category_label(obj.category), steps=list(obj.steps or [])[:4],
                    documents=list(obj.documents or [])[:6], forms=related_forms(obj, forms_by_code))
    else:
        base.update(id=item["id"], title=item["filename"],
                    subtitle=" · ".join(x for x in ("Your document", item["doc_type_label"], item["file_type"]) if x),
                    filename=item["filename"], file_type=item["file_type"], doc_type_label=item["doc_type_label"],
                    uploaded_at=item["uploaded_at"], open_url=f"/app?doc={item['id']}",
                    file_url=f"/api/documents/{item['id']}/file")
    return base


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------
@bp.get("")
@login_required_api
def search():
    query = " ".join((request.args.get("q") or "").split())
    kind = (request.args.get("type") or "all").strip().lower()
    if not query:
        return error(EMPTY_QUERY_MSG, 400)
    if len(query) > semantic.MAX_QUERY_CHARS:
        return error(f"The query is too long (max {semantic.MAX_QUERY_CHARS} characters).", 400)
    if kind != "all" and kind not in TYPES:
        return error("Unknown result type. Use all, form, regulation or document.", 400)
    try:
        limit = max(1, min(int(request.args.get("limit", DEFAULT_LIMIT)), MAX_LIMIT))
    except ValueError:
        return error("limit must be a number.", 400)

    empty_counts = {"all": 0, **{t: 0 for t in TYPES}}
    base = {"query": query, "type": kind, "results": [], "counts": empty_counts,
            "understood": {"concepts": [], "keywords": []}, "message": None}

    understood = semantic.understand(query)
    if not understood["words"]:                      # only filler words, e.g. "I need a form"
        return jsonify({**base, "message": VAGUE_QUERY_MSG}), 200

    index = build_index(g.user)
    info, hits = semantic.search(query, index, limit=MAX_LIMIT)
    counts = {"all": len(hits), **{t: sum(1 for h in hits if h["entry"].kind == t) for t in TYPES}}
    if kind != "all":
        hits = [h for h in hits if h["entry"].kind == kind]
    hits = hits[:limit]

    forms_by_code = {f.code: f for f in active_forms()}
    results = [result_dict(h, forms_by_code) for h in hits]
    return jsonify({
        "query": query, "type": kind, "results": results, "counts": counts,
        "understood": {"concepts": info["labels"], "keywords": info["words"]},
        "message": None if results else not_found_message(query),
    }), 200
