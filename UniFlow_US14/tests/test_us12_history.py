"""US12 — student/applicant history across requests and document uploads."""
import hashlib
from datetime import datetime, timezone

import pytest

from uniflow.extensions import db
from uniflow.models import (AIMethod, Document, DocumentClassification, DocumentStatus,
                            Request, RequestAttachment, RequestStatus, RequestStatusChange, User)
from .factories import make_pdf
from .helpers import STUDENT_EMAIL, register


def make_history(app, email=STUDENT_EMAIL, request_number=42):
    """Populate both existing tables without relying on US8 form-submission fixtures."""
    content = make_pdf(["My university document"])
    with app.app_context():
        user = User.query.filter_by(email=email).one()
        req = Request(user_id=user.id, number=request_number, form_code="LEAVE",
                      form_title="Academic Leave", status=RequestStatus.in_review,
                      submitted_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
                      comment="Please process my leave")
        db.session.add(req)
        db.session.flush()
        att = RequestAttachment(request_id=req.id, slot="form", label="Signed form",
                                original_filename="leave.pdf", file_ext="pdf", mime_type="application/pdf",
                                file_data=content, size_bytes=len(content), sha256=hashlib.sha256(content).hexdigest())
        db.session.add(att)
        db.session.add(RequestStatusChange(request_id=req.id, new_status=RequestStatus.submitted,
                                           created_at=datetime(2026, 11, 1, tzinfo=timezone.utc)))
        db.session.add(RequestStatusChange(request_id=req.id, old_status=RequestStatus.submitted,
                                           new_status=RequestStatus.in_review, note="Being reviewed",
                                           created_at=datetime(2026, 11, 2, tzinfo=timezone.utc)))
        doc = Document(user_id=user.id, original_filename="my-transcript.pdf", file_ext="pdf",
                       mime_type="application/pdf", file_data=content, size_bytes=len(content),
                       sha256=hashlib.sha256(content).hexdigest(), status=DocumentStatus.processed,
                       uploaded_at=datetime(2026, 11, 3, tzinfo=timezone.utc))
        db.session.add(doc)
        db.session.flush()
        db.session.add(DocumentClassification(document_id=doc.id, doc_type="transcript", confidence=0.95,
                                              method=AIMethod.rules))
        db.session.commit()
        return str(req.id), str(doc.id), att.id, content


def test_us12_history_requires_login(client):
    assert client.get("/api/history").status_code == 401
    assert client.get("/history").status_code == 302


def test_us12_history_page_and_sidebar(auth_client):
    response = auth_client.get("/history")
    assert response.status_code == 200
    assert b"My History" in response.data
    assert b"history-filters" in response.data
    assert b"/static/history.js" in response.data
    assert b'aria-current="page"' in response.data


def test_us12_empty_history(auth_client):
    data = auth_client.get("/api/history").get_json()
    assert data == {"items": [], "total": 0, "counts": {"requests": 0, "documents": 0, "total": 0}}


def test_us12_combined_history_and_metadata(auth_client, app):
    req_id, doc_id, att_id, content = make_history(app)
    response = auth_client.get("/api/history")
    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"]
    data = response.get_json()
    assert data["counts"] == {"requests": 1, "documents": 1, "total": 2}
    assert data["total"] == 2
    assert [(item["kind"], item["id"]) for item in data["items"]] == [
        ("document", doc_id), ("request", req_id)]
    assert data["items"][0]["doc_type_label"] == "Transcript"
    assert data["items"][1]["number"] == "REQ-000042"
    assert data["items"][1]["attachments"] == 1
    assert all("file_data" not in row and "text" not in row and "comment" not in row for row in data["items"])


def test_us12_search_filter_status_sort(auth_client, app):
    make_history(app)
    def get(**kwargs):
        return auth_client.get("/api/history", query_string=kwargs).get_json()["items"]

    assert [x["kind"] for x in get(kind="request")] == ["request"]
    assert [x["kind"] for x in get(kind="document")] == ["document"]
    assert [x["kind"] for x in get(q="REQ-000042")] == ["request"]
    assert [x["kind"] for x in get(q="leave")] == ["request"]
    assert [x["kind"] for x in get(q="TrAnScRiPt")] == ["document"]
    assert [x["kind"] for x in get(status="in_review")] == ["request"]
    assert [x["kind"] for x in get(status="processed")] == ["document"]
    assert [x["kind"] for x in get(sort="oldest")] == ["request", "document"]
    assert get(q="not-a-real-file") == []


@pytest.mark.parametrize("params", [
    {"kind": "archive"}, {"status": "pending"}, {"sort": "random"}, {"q": "x" * 201},
])
def test_us12_bad_filters_rejected(auth_client, params):
    response = auth_client.get("/api/history", query_string=params)
    assert response.status_code == 400
    assert "error" in response.get_json()


def test_us12_request_detail_status_history_and_attachment(auth_client, app):
    req_id, doc_id, att_id, raw = make_history(app)
    detail = auth_client.get("/api/requests/" + req_id).get_json()
    assert detail["form_title"] == "Academic Leave"
    assert [change["status"] for change in detail["history"]] == ["submitted", "in_review"]
    assert detail["history"][1]["note"] == "Being reviewed"
    assert len(detail["files"]) == 1
    assert auth_client.get(detail["files"][0]["download_url"]).data == raw
    assert auth_client.get("/api/documents/" + doc_id + "/file").data == raw


def test_us12_another_users_history_and_files_stay_private(auth_client, app):
    mine_req, mine_doc, mine_att, _ = make_history(app, request_number=42)
    other = app.test_client()
    assert register(other, email="other@stu.sdu.edu.kz", full_name="Other Student").status_code == 201
    other_req, other_doc, other_att, _ = make_history(app, email="other@stu.sdu.edu.kz", request_number=43)

    my_items = auth_client.get("/api/history").get_json()["items"]
    assert {x["id"] for x in my_items} == {mine_req, mine_doc}
    other_items = other.get("/api/history").get_json()["items"]
    assert {x["id"] for x in other_items} == {other_req, other_doc}

    assert auth_client.get("/api/requests/" + other_req).status_code == 404
    assert auth_client.get("/api/requests/" + other_req + "/attachments/" + str(other_att)).status_code == 404
    assert auth_client.get("/api/documents/" + other_doc).status_code == 404
    assert auth_client.get("/api/documents/" + other_doc + "/file").status_code == 404
    assert other.get("/api/requests/" + mine_req).status_code == 404
    assert other.get("/api/documents/" + mine_doc).status_code == 404


def test_us12_applicant_can_access_history(client, app):
    assert register(client, email="applicant@example.com", role="applicant").status_code == 201
    assert client.get("/history").status_code == 200
    assert client.get("/api/history").status_code == 200
