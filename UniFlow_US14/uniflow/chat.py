"""US7 AI assistant — chat API. Answers come only from the procedures
knowledge base (table faq_entries); see ai/assistant.py.

    POST   /api/assistant/ask       {"question": "..."} -> the assistant's message
                                    (follow-ups use the last answer of this chat as context)
    GET    /api/assistant/history   last messages + example questions
    DELETE /api/assistant/history   clear my chat
"""
from datetime import datetime, timedelta, timezone

from flask import Blueprint, g, jsonify, request

from ai import assistant as ai_assistant
from .auth import login_required_api
from .errors import error
from .extensions import db
from .forms import forms_by_codes
from .knowledge import active_faq, form_dict
from .models import AIMethod, AssistantMessage, FaqEntry

bp = Blueprint("assistant", __name__, url_prefix="/api/assistant")

HISTORY_LIMIT = 50
EMPTY_QUESTION_MSG = "Type your question, for example \"How do I take academic leave?\""
SUGGESTED_CODES = ("FAQ-ACAD-LEAVE", "FAQ-CERT-STUDY", "FAQ-DORM", "FAQ-RETAKE")
CONTEXT_TTL = timedelta(minutes=30)  # an older answer is not used as context for a follow-up


def _iso(dt):
    return dt.isoformat() if dt else None


def message_dict(msg, faq_by_code):
    def refs(codes):
        return [{"code": c, "question": faq_by_code[c].question} for c in codes or [] if c in faq_by_code]

    form_codes, documents, steps = [], [], []
    for code in msg.sources or []:
        if code in faq_by_code:
            entry = faq_by_code[code]
            form_codes += entry.form_codes or []
            documents += [d for d in entry.documents or [] if d not in documents]
            steps += entry.steps or []
    context = faq_by_code.get(msg.context_source) if msg.context_source else None
    return {
        "id": msg.id,
        "role": msg.role,
        "content": msg.content,
        "status": msg.status,
        "method": msg.method.value if msg.method else None,
        "sources": refs(msg.sources),
        "related": refs(msg.related),
        "forms": [form_dict(f) for f in forms_by_codes(form_codes)],
        # US7: an answer always says what to bring and what to do
        "documents": documents if msg.role == "assistant" else [],
        "steps": steps if msg.role == "assistant" else [],
        "context": {"code": context.code, "question": context.question} if context else None,
        "created_at": _iso(msg.created_at),
    }


def faq_lookup(codes):
    codes = list({c for c in codes if c})
    if not codes:
        return {}
    return {e.code: e for e in FaqEntry.query.filter(FaqEntry.code.in_(codes))}


def previous_topic(user_id):
    """The last answer in this chat, if it is recent and came from the knowledge base."""
    last = (AssistantMessage.query.filter_by(user_id=user_id, role="assistant")
            .order_by(AssistantMessage.created_at.desc(), AssistantMessage.id.desc()).first())
    if last is None or last.status != "answered" or not last.sources:
        return None
    created = last.created_at
    if created is not None and created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if created is not None and datetime.now(timezone.utc) - created > CONTEXT_TTL:
        return None
    question = (AssistantMessage.query.filter_by(user_id=user_id, role="user")
                .filter(AssistantMessage.id < last.id)
                .order_by(AssistantMessage.id.desc()).first())
    return {"code": last.sources[0], "question": question.content if question else None}


def suggestions():
    entries = {e.code: e for e in active_faq()}
    picked = [entries[c] for c in SUGGESTED_CODES if c in entries] or list(entries.values())[:4]
    return [{"code": e.code, "question": e.question} for e in picked]


@bp.post("/ask")
@login_required_api
def ask():
    data = request.get_json(silent=True)
    question = data.get("question") if isinstance(data, dict) else None
    question = question.strip() if isinstance(question, str) else ""
    if not question:
        return error(EMPTY_QUESTION_MSG, 400)
    if len(question) > ai_assistant.MAX_QUESTION_CHARS:
        return error(f"The question is too long (max {ai_assistant.MAX_QUESTION_CHARS} characters).", 400)

    entries = [e.as_search_item() for e in active_faq()]
    result = ai_assistant.answer(question, entries, previous=previous_topic(g.user.id))

    user_msg = AssistantMessage(user_id=g.user.id, role="user", content=question, sources=[], related=[])
    bot_msg = AssistantMessage(user_id=g.user.id, role="assistant", content=result["answer"],
                               status=result["status"], sources=result["sources"],
                               related=result["related"], method=AIMethod(result["method"]),
                               context_source=result.get("context"))
    db.session.add_all([user_msg, bot_msg])
    db.session.commit()

    lookup = faq_lookup(result["sources"] + result["related"] + [result.get("context")])
    return jsonify({"question": message_dict(user_msg, lookup),
                    "answer": message_dict(bot_msg, lookup)}), 200


@bp.get("/history")
@login_required_api
def history():
    rows = (AssistantMessage.query.filter_by(user_id=g.user.id)
            .order_by(AssistantMessage.created_at.desc(), AssistantMessage.id.desc())
            .limit(HISTORY_LIMIT).all())
    rows.reverse()
    lookup = faq_lookup([c for m in rows for c in (m.sources or []) + (m.related or []) + [m.context_source]])
    return jsonify({"messages": [message_dict(m, lookup) for m in rows],
                    "suggestions": suggestions()}), 200


@bp.delete("/history")
@login_required_api
def clear_history():
    deleted = AssistantMessage.query.filter_by(user_id=g.user.id).delete()
    db.session.commit()
    return jsonify({"deleted": deleted}), 200
