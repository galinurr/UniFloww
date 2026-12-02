"""US6 Find the Required Form — API tests (PostgreSQL)."""
import io

import pytest

from ai import service as ai_service
from uniflow.cli import seed_departments
from uniflow.extensions import db
from uniflow.knowledge import seed_knowledge
from uniflow.knowledge_data import FAQ, FORMS
from uniflow.models import AssistantMessage, FaqEntry, UniversityForm

from .helpers import count, register


@pytest.fixture
def knowledge(app, monkeypatch):
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: None)
    with app.app_context():
        seed_departments()
        seed_knowledge()


def form_id(app, code):
    with app.app_context():
        return UniversityForm.query.filter_by(code=code).one().id


# ---------------------------------------------------------------------------
# Data in the database
# ---------------------------------------------------------------------------
def test_seed_stores_forms_and_faq_in_db(app, knowledge):
    assert count(app, UniversityForm) == len(FORMS)
    assert count(app, FaqEntry) == len(FAQ)
    with app.app_context():
        form = UniversityForm.query.filter_by(code="DORM").one()
        assert form.department.code == "DORM"
        assert form.file_data[:2] == b"PK"  # DOCX template generated


def test_seed_is_idempotent_and_deactivates_removed_items(app, knowledge):
    with app.app_context():
        db.session.add(FaqEntry(code="FAQ-OLD", category="general", question="Old?", answer="Old.",
                                keywords=[], form_codes=[]))
        db.session.commit()
        seed_knowledge()
        assert UniversityForm.query.count() == len(FORMS)
        assert FaqEntry.query.filter_by(code="FAQ-OLD").one().is_active is False


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------
def test_search_requires_login(client, knowledge):
    assert client.get("/api/forms/search?q=справка").status_code == 401


def test_search_returns_matching_form(auth_client, knowledge):
    resp = auth_client.get("/api/forms/search", query_string={"q": "мне нужна справка для военкомата"})
    assert resp.status_code == 200
    body = resp.get_json()
    top = body["results"][0]
    assert top["code"] == "MIL-CERT"
    assert top["title"] and top["description"] and top["category_label"] == "Military"
    assert top["file_url"] == f"/api/forms/{top['id']}/file"
    assert body["message"] is None


def test_applicant_can_search_too(client, knowledge):
    register(client, email="future@gmail.com", role="applicant")
    body = client.get("/api/forms/search?q=admission").get_json()
    assert body["results"][0]["code"] == "ADMISSION"


def test_empty_query_is_400(auth_client, knowledge):
    for q in ("", "   "):
        resp = auth_client.get("/api/forms/search", query_string={"q": q})
        assert resp.status_code == 400
        assert "error" in resp.get_json()


def test_too_long_query_is_400(auth_client, knowledge):
    assert auth_client.get("/api/forms/search", query_string={"q": "a" * 501}).status_code == 400


def test_nothing_found_returns_message_and_categories(auth_client, knowledge):
    body = auth_client.get("/api/forms/search?q=pizza delivery").get_json()
    assert body["results"] == []
    assert body["message"]
    assert {c["code"] for c in body["categories"]} >= {"academic", "certificates"}


def test_vague_query_asks_for_more_words(auth_client, knowledge):
    body = auth_client.get("/api/forms/search?q=I need a form").get_json()
    assert body["results"] == [] and "more words" in body["message"]


def test_catalogue_and_category_filter(auth_client, knowledge):
    body = auth_client.get("/api/forms").get_json()
    assert len(body["forms"]) == len(FORMS)
    finance = auth_client.get("/api/forms?category=finance").get_json()["forms"]
    assert finance and all(f["category"] == "finance" for f in finance)


def test_inactive_form_is_hidden(app, auth_client, knowledge):
    fid = form_id(app, "DORM")
    with app.app_context():
        db.session.get(UniversityForm, fid).is_active = False
        db.session.commit()
    assert auth_client.get(f"/api/forms/{fid}").status_code == 404
    codes = [r["code"] for r in auth_client.get("/api/forms/search?q=общежитие").get_json()["results"]]
    assert "DORM" not in codes


def test_download_form_file(app, auth_client, knowledge):
    fid = form_id(app, "ACAD-LEAVE")
    resp = auth_client.get(f"/api/forms/{fid}/file")
    assert resp.status_code == 200
    assert resp.data[:2] == b"PK"
    assert "attachment" in resp.headers["Content-Disposition"]
    import docx
    text = "\n".join(p.text for p in docx.Document(io.BytesIO(resp.data)).paragraphs)
    assert "ACADEMIC LEAVE" in text and "Sample form" in text


def test_download_requires_login(app, client, knowledge):
    fid = form_id(app, "ACAD-LEAVE")
    assert client.get(f"/api/forms/{fid}/file", headers={"Accept": "application/json"}).status_code == 401


def test_pages_render(auth_client, knowledge):
    assert auth_client.get("/forms").status_code == 200
    assert auth_client.get("/assistant").status_code == 200


# ---------------------------------------------------------------------------
# Assistant
# ---------------------------------------------------------------------------
def ask(client, question):
    return client.post("/api/assistant/ask", json={"question": question})


def test_assistant_answers_from_knowledge_base_with_form(auth_client, knowledge):
    resp = ask(auth_client, "Как взять академический отпуск?")
    assert resp.status_code == 200
    ans = resp.get_json()["answer"]
    assert ans["status"] == "answered" and ans["method"] == "rules"
    assert ans["sources"][0]["code"] == "FAQ-ACAD-LEAVE"
    assert [f["code"] for f in ans["forms"]] == ["ACAD-LEAVE"]


def test_assistant_empty_question_is_400(auth_client, knowledge):
    for body in ({"question": ""}, {"question": "   "}, {}, {"question": 5}):
        assert auth_client.post("/api/assistant/ask", json=body).status_code == 400


def test_assistant_off_topic(auth_client, knowledge):
    ans = ask(auth_client, "Who won the football match yesterday?").get_json()["answer"]
    assert ans["status"] == "off_topic" and ans["forms"] == []


def test_history_is_saved_per_user_and_can_be_cleared(app, client, knowledge):
    register(client)
    ask(client, "How do I get a place in the dormitory?")
    hist = client.get("/api/assistant/history").get_json()
    assert [m["role"] for m in hist["messages"]] == ["user", "assistant"]
    assert hist["suggestions"]
    assert count(app, AssistantMessage) == 2

    other = app.test_client()
    register(other, email="other@sdu.edu.kz")
    assert other.get("/api/assistant/history").get_json()["messages"] == []

    assert client.delete("/api/assistant/history").get_json()["deleted"] == 2
    assert client.get("/api/assistant/history").get_json()["messages"] == []


def test_assistant_requires_login(client, knowledge):
    assert ask(client, "How do I take academic leave?").status_code == 401
