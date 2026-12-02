"""US5 Summarize University Documents.

Organized like the US5 sheet: test scripts, the two Given/When/Then
scenarios, then the four rules (summary after text extraction; 3-5 bullets;
same language as the document; saved in the database)."""
import re

import pytest

from ai import service as ai_service
from ai.llm import AIProviderError
from ai.schema import SUMMARY_MAX_BULLETS, SUMMARY_MIN_BULLETS
from uniflow.models import AIMethod, Document, DocumentSummary
from uniflow.services import SUMMARY_FAILED_MESSAGE

from .factories import REGULATION_LINES, make_blank_pdf, make_docx
from .helpers import count, register, upload

RUSSIAN_LINES = [
    "Правила перевода в другой университет.",
    "Студенты должны подать заявление не позднее 25 августа 2026 года.",
    "Необходимо предоставить копию паспорта, транскрипт и две фотографии.",
    "Заявление рассматривается деканатом в течение 10 рабочих дней.",
    "Решение отправляется студенту по электронной почте.",
]


def long_regulation_lines(n=60):
    lines = []
    for i in range(1, n + 1):
        lines.append(f"Section {i} describes general provisions of the academic policy in detail.")
        if i % 6 == 0:
            lines.append(f"Students must submit form {i} to the Registrar no later than 1 September 2026.")
    return lines


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


@pytest.fixture
def regulation(auth_client):
    body = upload(auth_client, make_docx(REGULATION_LINES), "transfer-rules.docx").get_json()
    assert body["status"] == "processed"
    return body


def summarize(client, doc_id):
    return client.post(f"/api/documents/{doc_id}/summary")


class FakeSummaryLLM:
    def __init__(self, bullets):
        self.bullets = bullets

    def classify(self, text):
        raise AIProviderError("use rules")

    def extract(self, text, doc_type):
        raise AIProviderError("use rules")

    def summarize(self, text):
        return self.bullets


class BrokenProvider:
    """Simulates the whole AI layer being unavailable."""
    def summarize(self, text):
        raise RuntimeError("AI service is down")


# ---------------------------------------------------------------------------
# Test scripts
# ---------------------------------------------------------------------------
def test_script_long_document_gives_short_bulleted_summary(auth_client):
    doc = upload(auth_client, make_docx(long_regulation_lines()), "policy.docx").get_json()
    assert len(doc["text"].split()) > 500
    resp = summarize(auth_client, doc["id"])
    assert resp.status_code == 201
    bullets = resp.get_json()["bullets"]
    assert SUMMARY_MIN_BULLETS <= len(bullets) <= SUMMARY_MAX_BULLETS
    assert sum(len(b.split()) for b in bullets) < len(doc["text"].split()) / 5


def test_script_valid_document_shows_key_requirements(auth_client, regulation):
    joined = " ".join(summarize(auth_client, regulation["id"]).get_json()["bullets"])
    assert "25 August 2026" in joined            # deadline
    assert "copy of the passport" in joined      # required documents
    assert "must" in joined                      # requirement


def test_script_empty_document_shows_error(auth_client):
    body = upload(auth_client, make_blank_pdf(), "scan.pdf").get_json()
    resp = summarize(auth_client, body["id"])
    assert resp.status_code == 422
    assert "no extracted text" in resp.get_json()["error"]


def test_script_ai_fails_shows_summary_generation_failed(auth_client, app, monkeypatch, regulation):
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: None)
    monkeypatch.setattr(ai_service, "_rules", BrokenProvider())
    resp = summarize(auth_client, regulation["id"])
    assert resp.status_code == 503
    assert resp.get_json()["error"] == SUMMARY_FAILED_MESSAGE
    assert "Summary generation failed" in resp.get_json()["error"]
    assert count(app, DocumentSummary) == 0


def test_script_original_document_unchanged(auth_client, app, regulation):
    before = auth_client.get(f"/api/documents/{regulation['id']}/file").data
    assert summarize(auth_client, regulation["id"]).status_code == 201
    after = auth_client.get(f"/api/documents/{regulation['id']}/file").data
    assert after == before
    detail = auth_client.get(f"/api/documents/{regulation['id']}").get_json()
    assert detail["sha256"] == regulation["sha256"]
    assert detail["text"] == regulation["text"]
    with app.app_context():
        import hashlib
        row = Document.query.one()
        assert hashlib.sha256(row.file_data).hexdigest() == regulation["sha256"]


# ---------------------------------------------------------------------------
# Scenario 1: summary is successfully generated
# ---------------------------------------------------------------------------
def test_scenario_summary_generated_and_displayed(auth_client, regulation):
    resp = summarize(auth_client, regulation["id"])
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["bullets"] and all(isinstance(b, str) and b for b in body["bullets"])
    # what the UI renders after the click comes from the document detail
    assert auth_client.get(f"/api/documents/{regulation['id']}").get_json()["summary"] == body


def test_summary_based_only_on_document_text(auth_client, regulation):
    text = norm(auth_client.get(f"/api/documents/{regulation['id']}").get_json()["text"])
    for b in summarize(auth_client, regulation["id"]).get_json()["bullets"]:
        assert norm(b.rstrip("…")) in text


# ---------------------------------------------------------------------------
# Scenario 2: summary cannot be generated
# ---------------------------------------------------------------------------
def test_scenario_too_little_text_shows_clear_error(auth_client, app):
    doc = upload(auth_client, make_docx(["Application for a certificate of study."]), "short.docx").get_json()
    resp = summarize(auth_client, doc["id"])
    assert resp.status_code == 422
    assert resp.get_json()["error"].startswith("A summary cannot be generated")
    assert count(app, DocumentSummary) == 0


def test_scenario_failure_keeps_previous_summary(auth_client, monkeypatch, regulation):
    first = summarize(auth_client, regulation["id"]).get_json()
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: None)
    monkeypatch.setattr(ai_service, "_rules", BrokenProvider())
    assert summarize(auth_client, regulation["id"]).status_code == 503
    assert auth_client.get(f"/api/documents/{regulation['id']}/summary").get_json() == first


def test_llm_failure_falls_back_to_rules(auth_client, monkeypatch, regulation):
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: FakeSummaryLLM("not a list"))
    body = summarize(auth_client, regulation["id"]).get_json()
    assert body["method"] == "rules"
    assert SUMMARY_MIN_BULLETS <= len(body["bullets"]) <= SUMMARY_MAX_BULLETS


# ---------------------------------------------------------------------------
# Rule: summarization starts after document text extraction
# ---------------------------------------------------------------------------
def test_rule_summary_requires_extracted_text(auth_client, app):
    body = upload(auth_client, make_blank_pdf(), "scan.pdf").get_json()
    assert body["status"] == "failed" and not body["text"]
    assert summarize(auth_client, body["id"]).status_code == 422
    assert count(app, DocumentSummary) == 0


# ---------------------------------------------------------------------------
# Rule: the summary must contain 3-5 bullet points
# ---------------------------------------------------------------------------
def test_rule_summary_has_3_to_5_bullets(auth_client, regulation):
    bullets = summarize(auth_client, regulation["id"]).get_json()["bullets"]
    assert 3 <= len(bullets) <= 5


def test_rule_llm_bullets_capped_at_5(auth_client, monkeypatch, regulation):
    many = [line for line in REGULATION_LINES]  # 7 grounded sentences
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: FakeSummaryLLM(many))
    body = summarize(auth_client, regulation["id"]).get_json()
    assert body["method"] == "llm" and len(body["bullets"]) == 5


def test_rule_llm_invented_numbers_dropped(auth_client, monkeypatch, regulation):
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: FakeSummaryLLM([
        "Submit the application by 25 August 2026.",
        "Bring a copy of your passport and two photos.",
        "The Dean's Office reviews it within 10 working days.",
        "The fee is 50000 tenge.",                     # not in the document
    ]))
    body = summarize(auth_client, regulation["id"]).get_json()
    assert body["method"] == "llm"
    assert body["bullets"] == ["Submit the application by 25 August 2026.",
                               "Bring a copy of your passport and two photos.",
                               "The Dean's Office reviews it within 10 working days."]


def test_rule_llm_with_fewer_than_3_valid_bullets_falls_back(auth_client, monkeypatch, regulation):
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: FakeSummaryLLM([
        "Submit the application by 25 August 2026.",
        "The fee is 50000 tenge.",                     # dropped -> only 1 left
    ]))
    body = summarize(auth_client, regulation["id"]).get_json()
    assert body["method"] == "rules"
    assert 3 <= len(body["bullets"]) <= 5


# ---------------------------------------------------------------------------
# Rule: the summary must be in the same language as the original document
# ---------------------------------------------------------------------------
def test_rule_russian_document_gets_russian_summary(auth_client):
    doc = upload(auth_client, make_docx(RUSSIAN_LINES), "perevod.docx").get_json()
    bullets = summarize(auth_client, doc["id"]).get_json()["bullets"]
    assert 3 <= len(bullets) <= 5
    assert all(ai_service.text_script(b) == "cyrillic" for b in bullets)


def test_rule_llm_bullets_in_other_language_rejected(auth_client, monkeypatch):
    doc = upload(auth_client, make_docx(RUSSIAN_LINES), "perevod.docx").get_json()
    monkeypatch.setattr(ai_service, "get_llm_provider", lambda: FakeSummaryLLM([
        "Submit the application no later than 25 August 2026.",
        "A copy of the passport and two photos are required.",
        "The Dean's Office reviews it within 10 working days.",
    ]))
    body = summarize(auth_client, doc["id"]).get_json()
    assert body["method"] == "rules"          # English answer for a Russian document -> not used
    assert all(ai_service.text_script(b) == "cyrillic" for b in body["bullets"])


def test_text_script_detection():
    assert ai_service.text_script("Students must submit the application.") == "latin"
    assert ai_service.text_script("Студенты должны подать заявление.") == "cyrillic"
    assert ai_service.text_script("Өтініш 25 тамызға дейін беріледі.") == "cyrillic"
    assert ai_service.text_script("25.08.2026") is None


# ---------------------------------------------------------------------------
# Rule: the system saves the generated summary in the database
# ---------------------------------------------------------------------------
def test_rule_summary_saved_in_database(auth_client, app, regulation):
    created = summarize(auth_client, regulation["id"]).get_json()
    got = auth_client.get(f"/api/documents/{regulation['id']}/summary")
    assert got.status_code == 200
    assert got.get_json()["bullets"] == created["bullets"]
    assert got.get_json()["method"] == "rules"
    with app.app_context():
        row = DocumentSummary.query.one()
        assert row.method == AIMethod.rules and row.bullets == created["bullets"]
        assert str(row.document_id) == regulation["id"]


def test_regenerating_replaces_summary(auth_client, app, regulation):
    summarize(auth_client, regulation["id"])
    summarize(auth_client, regulation["id"])
    assert count(app, DocumentSummary) == 1


def test_get_summary_before_generation(auth_client, regulation):
    resp = auth_client.get(f"/api/documents/{regulation['id']}/summary")
    assert resp.status_code == 404
    assert resp.get_json()["error"] == "No summary yet. Generate one first."


def test_summary_deleted_with_document(auth_client, app, regulation):
    summarize(auth_client, regulation["id"])
    assert auth_client.delete(f"/api/documents/{regulation['id']}").status_code == 200
    assert count(app, DocumentSummary) == 0


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------
def test_other_user_cannot_summarize(client):
    register(client, email="owner@stu.sdu.edu.kz")
    doc_id = upload(client, make_docx(REGULATION_LINES), "rules.docx").get_json()["id"]
    client.post("/api/logout")
    register(client, email="intruder@stu.sdu.edu.kz")
    assert client.post(f"/api/documents/{doc_id}/summary").status_code == 404
    assert client.get(f"/api/documents/{doc_id}/summary").status_code == 404


def test_summary_requires_login(client):
    assert client.post("/api/documents/00000000-0000-0000-0000-000000000000/summary").status_code == 401
