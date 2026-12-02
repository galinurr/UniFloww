"""US7 Get Help with University Procedures.

Maps the US7 sheet to tests:
  test scripts  (Pass) clear question -> correct answer
                (Pass) follow-up question -> context is kept
                (Fail) unknown question -> "I don't have information about this"
                (Fail) non-university question -> the assistant refuses
                (Pass) answer includes required documents and steps
  G/W/T + rules: chat on the help page, only university questions,
                 documents and steps in answers, context for follow-ups.
The first block runs without the database; the API block uses PostgreSQL.
"""
from datetime import timedelta

import pytest

from ai import assistant, service
from uniflow.cli import seed_departments
from uniflow.extensions import db
from uniflow.knowledge import seed_knowledge
from uniflow.knowledge_data import FAQ, FAQ_DETAILS
from uniflow.models import AssistantMessage

from .helpers import register

ITEMS = [{**e, **FAQ_DETAILS[e["code"]]} for e in FAQ]
BY_CODE = {e["code"]: e for e in ITEMS}
LEAVE = {"question": "How do I take academic leave?", "code": "FAQ-ACAD-LEAVE"}
NO_INFO = "I don't have information about this"


@pytest.fixture
def no_llm(monkeypatch):
    monkeypatch.setattr(service, "get_llm_provider", lambda: None)


class RecordingLLM:
    def __init__(self, answer):
        self.answer, self.questions, self.entries = answer, [], []

    def answer_question(self, question, entries):
        self.questions.append(question)
        self.entries.append([e["code"] for e in entries])
        return self.answer


# ---------------------------------------------------------------------------
# Knowledge base: every procedure has documents and steps
# ---------------------------------------------------------------------------
def test_every_procedure_lists_documents_and_steps():
    for e in ITEMS:
        assert e["documents"], e["code"]
        assert len(e["steps"]) >= 2, e["code"]


# ---------------------------------------------------------------------------
# Test scripts (rules, offline)
# ---------------------------------------------------------------------------
def test_script_clear_question_correct_answer(no_llm):
    res = assistant.answer("How do I apply for academic leave?", ITEMS)
    assert res["status"] == "answered" and res["sources"] == ["FAQ-ACAD-LEAVE"]
    assert res["context"] is None


@pytest.mark.parametrize("question", [
    "What documents do I need for it?",
    "А какие документы для этого нужны?",
    "Ол үшін қандай құжаттар керек?",
])
def test_script_follow_up_keeps_context_and_lists_documents(no_llm, question):
    res = assistant.answer(question, ITEMS, previous=LEAVE)
    assert res["status"] == "answered"
    assert res["sources"] == ["FAQ-ACAD-LEAVE"] and res["context"] == "FAQ-ACAD-LEAVE"
    for doc in BY_CODE["FAQ-ACAD-LEAVE"]["documents"]:
        assert doc in res["answer"]


def test_follow_up_about_steps_lists_the_steps(no_llm):
    res = assistant.answer("What are the steps for it?", ITEMS, previous=LEAVE)
    assert res["context"] == "FAQ-ACAD-LEAVE"
    assert res["answer"].startswith("Steps for")
    assert "1. Fill in the Application for academic leave" in res["answer"]


def test_follow_up_where_to_submit_returns_the_procedure(no_llm):
    res = assistant.answer("Where do I submit it?", ITEMS, previous=LEAVE)
    assert res["context"] == "FAQ-ACAD-LEAVE"            # "submit" alone does not switch to FAQ-SUBMIT
    assert "Dean's Office" in res["answer"]


def test_short_question_without_own_match_continues_the_topic(no_llm):
    res = assistant.answer("What is the deadline?", ITEMS, previous=LEAVE)
    assert res["context"] == "FAQ-ACAD-LEAVE"


@pytest.mark.parametrize("question, code", [
    ("What about the dormitory?", "FAQ-DORM"),
    ("Is it possible to get an official transcript?", "FAQ-TRANSCRIPT"),
    ("Как получить справку с места учебы?", "FAQ-CERT-STUDY"),
])
def test_new_topic_is_not_treated_as_follow_up(no_llm, question, code):
    res = assistant.answer(question, ITEMS, previous=LEAVE)
    assert res["sources"] == [code] and res["context"] is None


def test_follow_up_without_previous_answer_is_not_invented(no_llm):
    res = assistant.answer("What documents do I need for it?", ITEMS)
    assert res["status"] != "answered" and res["sources"] == []


def test_script_unknown_question_says_no_information(no_llm):
    res = assistant.answer("When is the library open on Sunday?", ITEMS)
    assert res["status"] == "no_answer"
    assert res["answer"].startswith(NO_INFO)
    assert "Registrar's Office" in res["answer"]          # offers whom to contact


def test_script_non_university_question_is_refused(no_llm):
    res = assistant.answer("Who will win the football match tonight?", ITEMS)
    assert res["status"] == "off_topic" and res["sources"] == []
    assert res["answer"].startswith(NO_INFO)


def test_llm_receives_previous_question_for_a_follow_up(monkeypatch):
    fake = RecordingLLM({"in_scope": True, "answer": "Bring a medical report and a copy of your ID.",
                         "sources": ["FAQ-ACAD-LEAVE"]})
    monkeypatch.setattr(service, "get_llm_provider", lambda: fake)
    res = assistant.answer("What documents do I need for it?", ITEMS, previous=LEAVE)
    assert "Previous question: How do I take academic leave?" in fake.questions[0]
    assert fake.entries[0][0] == "FAQ-ACAD-LEAVE"         # the topic is given to the model first
    assert res["method"] == "llm" and res["context"] == "FAQ-ACAD-LEAVE"


def test_llm_refusal_of_a_follow_up_keeps_the_rules_answer(monkeypatch):
    monkeypatch.setattr(service, "get_llm_provider", lambda: RecordingLLM({"in_scope": False}))
    res = assistant.answer("What documents do I need for it?", ITEMS, previous=LEAVE)
    assert res["status"] == "answered" and res["method"] == "rules" and res["context"] == "FAQ-ACAD-LEAVE"


# ---------------------------------------------------------------------------
# API (PostgreSQL)
# ---------------------------------------------------------------------------
@pytest.fixture
def knowledge(app, monkeypatch):
    monkeypatch.setattr(service, "get_llm_provider", lambda: None)
    with app.app_context():
        seed_departments()
        seed_knowledge()


def ask(client, question):
    resp = client.post("/api/assistant/ask", json={"question": question})
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["answer"]


def test_gwt_answer_with_required_documents_and_steps(auth_client, knowledge):
    # Given the knowledge base is available and the user is logged in
    # When the user asks "How do I apply for academic leave?"
    ans = ask(auth_client, "How do I apply for academic leave?")
    # Then a clear answer with required documents and steps is displayed
    assert ans["status"] == "answered"
    assert ans["documents"] == FAQ_DETAILS["FAQ-ACAD-LEAVE"]["documents"]
    assert ans["steps"] == FAQ_DETAILS["FAQ-ACAD-LEAVE"]["steps"]
    assert ans["forms"][0]["code"] == "ACAD-LEAVE" and ans["forms"][0]["submit_url"]


def test_gwt_assistant_cannot_answer(auth_client, knowledge):
    for question in ("When is the library open on Sunday?", "Write me a poem about the sea"):
        ans = ask(auth_client, question)
        assert ans["status"] in ("no_answer", "off_topic")
        assert ans["content"].startswith(NO_INFO)
        assert ans["documents"] == [] and ans["steps"] == [] and ans["forms"] == []


def test_api_follow_up_keeps_context_and_is_saved(app, auth_client, knowledge):
    ask(auth_client, "How do I take academic leave?")
    ans = ask(auth_client, "What documents do I need for it?")
    assert ans["context"] == {"code": "FAQ-ACAD-LEAVE", "question": "How do I take academic leave?"}
    assert "Copy of your ID card" in ans["content"]
    hist = auth_client.get("/api/assistant/history").get_json()["messages"]
    assert hist[-1]["context"]["code"] == "FAQ-ACAD-LEAVE"   # survives a page reload
    with app.app_context():
        assert AssistantMessage.query.filter_by(context_source="FAQ-ACAD-LEAVE").count() == 1


def test_chained_follow_ups_stay_on_the_topic(auth_client, knowledge):
    ask(auth_client, "How do I get a place in the dormitory?")
    assert ask(auth_client, "What documents do I need for it?")["context"]["code"] == "FAQ-DORM"
    assert ask(auth_client, "And where do I submit it?")["context"]["code"] == "FAQ-DORM"


def test_context_is_dropped_after_clearing_the_chat(auth_client, knowledge):
    ask(auth_client, "How do I take academic leave?")
    auth_client.delete("/api/assistant/history")
    ans = ask(auth_client, "What documents do I need for it?")
    assert ans["context"] is None and ans["status"] != "answered"


def test_old_answer_is_not_used_as_context(app, auth_client, knowledge):
    ask(auth_client, "How do I take academic leave?")
    with app.app_context():
        for m in AssistantMessage.query.all():
            m.created_at = m.created_at - timedelta(hours=2)
        db.session.commit()
    assert ask(auth_client, "What documents do I need for it?")["context"] is None


def test_context_is_per_user(app, auth_client, knowledge):
    ask(auth_client, "How do I take academic leave?")
    other = app.test_client()
    register(other, email="other@sdu.edu.kz")
    assert ask(other, "What documents do I need for it?")["context"] is None


def test_rule_chat_field_is_on_the_help_page(auth_client, knowledge):
    html = auth_client.get("/assistant").get_data(as_text=True)
    assert 'id="question"' in html and 'id="ask-form"' in html
