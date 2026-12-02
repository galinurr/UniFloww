"""US8 Submit a Request (PostgreSQL).

Maps the US8 sheet to tests:
  test scripts  (Pass) complete form + documents -> request is submitted
                (Pass) valid files -> request is saved in the database
                (Fail) missing required document -> error message is shown
                (Fail) invalid file type -> submission is blocked
                (Pass) user receives a confirmation message
  constraints   all required documents attached; file types and sizes
                validated; the user must be logged in.
"""
import hashlib
import io

import pytest
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from uniflow import submissions
from uniflow.cli import seed_departments
from uniflow.extensions import db
from uniflow.knowledge import seed_knowledge
from uniflow.models import Request, RequestAttachment, RequestStatus, User, UserRole
from uniflow.verification import now_utc

from .factories import make_docx, make_pdf
from .filled_forms import filled_form
from .helpers import count, register, upload

JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


@pytest.fixture
def knowledge(app):
    with app.app_context():
        seed_departments()
        seed_knowledge()


def submit(client, form_code="ACAD-LEAVE", files=None, docs=None, extra=None, comment=None):
    """POST /api/requests. files: {slot: (bytes, filename)}, docs: {slot: document id}."""
    data = {}
    if form_code is not None:
        data["form_code"] = form_code
    if comment is not None:
        data["comment"] = comment
    for slot, (raw, name) in (files or {}).items():
        data[f"file:{slot}"] = (io.BytesIO(raw), name)
    for slot, doc_id in (docs or {}).items():
        data[f"doc:{slot}"] = doc_id
    if extra:
        data["file:extra"] = [(io.BytesIO(raw), name) for raw, name in extra]
    return client.post("/api/requests", data=data, content_type="multipart/form-data")


def leave_files(**override):
    files = {
        "form": (filled_form("ACAD-LEAVE"), "application.docx"),
        "reason_proof": (make_pdf(["Medical report", "Patient: Aigerim Sadykova"]), "medical.pdf"),
        "id_copy": (JPG, "id.jpg"),
    }
    files.update(override)
    return {k: v for k, v in files.items() if v is not None}


# ---------------------------------------------------------------------------
# Test scripts
# ---------------------------------------------------------------------------
def test_script_complete_form_and_documents_submitted(auth_client, knowledge):
    resp = submit(auth_client, files=leave_files(), comment="For the spring semester")
    assert resp.status_code == 201
    req = resp.get_json()["request"]
    assert req["status"] == "submitted" and req["status_label"] == "Submitted"
    assert req["number"].startswith("REQ-")
    assert req["form_code"] == "ACAD-LEAVE" and req["department"] == "Dean's Office"
    assert [f["slot"] for f in req["files"]] == ["form", "reason_proof", "id_copy"]
    assert req["comment"] == "For the spring semester"


def test_script_valid_files_saved_in_database(app, auth_client, knowledge):
    files = leave_files()
    req_id = submit(auth_client, files=files).get_json()["request"]["id"]
    with app.app_context():
        req = db.session.get(Request, __import__("uuid").UUID(req_id))
        assert req.status == RequestStatus.submitted and req.department.code == "DEAN"
        stored = {a.slot: a for a in req.attachments}
        for slot, (raw, name) in files.items():
            assert stored[slot].file_data == raw
            assert stored[slot].sha256 == hashlib.sha256(raw).hexdigest()
            assert stored[slot].original_filename == name
        assert stored["id_copy"].file_ext == "jpg" and stored["id_copy"].mime_type == "image/jpeg"


def test_script_missing_required_document_shows_error(app, auth_client, knowledge):
    resp = submit(auth_client, files=leave_files(id_copy=None))
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["error"].startswith("Attach all required documents before submitting")
    assert "Copy of your ID card" in body["error"]
    assert body["missing"] == [{"key": "id_copy", "label": "Copy of your ID card"}]
    assert count(app, Request) == 0 and count(app, RequestAttachment) == 0


def test_missing_completed_form_is_reported_too(auth_client, knowledge):
    body = submit(auth_client, files=leave_files(form=None, reason_proof=None)).get_json()
    assert [m["key"] for m in body["missing"]] == ["form", "reason_proof"]


@pytest.mark.parametrize("raw, name", [
    (b"MZ\x90\x00 fake program", "virus.exe"),
    (b"just some text", "notes.txt"),
    (b"\xd0\xcf\x11\xe0 old word", "old.doc"),
])
def test_script_invalid_file_type_blocks_submission(app, auth_client, knowledge, raw, name):
    resp = submit(auth_client, files=leave_files(reason_proof=(raw, name)))
    assert resp.status_code == 400
    assert "unsupported file type" in resp.get_json()["error"]
    assert count(app, Request) == 0


@pytest.mark.parametrize("raw, name", [
    (b"plain text pretending", "medical.pdf"),
    (make_pdf(), "photo.png"),
    (PNG, "scan.jpg"),
])
def test_file_content_must_match_its_type(app, auth_client, knowledge, raw, name):
    resp = submit(auth_client, files=leave_files(reason_proof=(raw, name)))
    assert resp.status_code == 400 and "not a real" in resp.get_json()["error"]
    assert count(app, Request) == 0


def test_script_user_receives_confirmation_message(auth_client, knowledge):
    body = submit(auth_client, files=leave_files()).get_json()
    number = body["request"]["number"]
    assert body["message"] == (f"Your request {number} (“Application for academic leave”) has been submitted "
                               f"to the Dean's Office. You can follow its status in My requests.")


# ---------------------------------------------------------------------------
# Constraints
# ---------------------------------------------------------------------------
def test_constraint_user_must_be_logged_in(app, client, knowledge):
    assert submit(client, files=leave_files()).status_code == 401
    assert client.get("/api/requests").status_code == 401
    assert count(app, Request) == 0


def test_staff_cannot_submit_requests(app, client, knowledge):
    with app.app_context():
        db.session.add(User(full_name="Staff", email="staff@uniflow.edu", role=UserRole.staff,
                            password_hash=generate_password_hash("staff-pass-123"), email_verified_at=now_utc(),
                            onboarded_at=now_utc()))
        db.session.commit()
    assert client.post("/api/login", json={"email": "staff@uniflow.edu", "password": "staff-pass-123"}).status_code == 200
    assert submit(client, files=leave_files()).status_code == 403


def test_applicant_can_submit(client, knowledge):
    register(client, email="dana@gmail.com", role="applicant")
    files = {"form": (filled_form("ADMISSION", "pdf", values={"Email": "dana@gmail.com"}), "admission.pdf"),
             "id_doc": (make_pdf(["ID"]), "id.pdf"), "school_cert": (make_pdf(["School"]), "school.pdf"),
             "unt_cert": (make_pdf(["UNT"]), "unt.pdf"), "photo": (PNG, "photo.png"),
             "medical_cert": (make_pdf(["Medical"]), "medical.pdf")}
    resp = submit(client, form_code="ADMISSION", files=files)
    assert resp.status_code == 201 and resp.get_json()["request"]["department"] == "Admissions Office"


def test_form_without_supporting_documents_needs_only_the_form(auth_client, knowledge):
    resp = submit(auth_client, form_code="CERT-STUDY", files={"form": (filled_form("CERT-STUDY", "pdf"), "request.pdf")})
    assert resp.status_code == 201
    assert resp.get_json()["request"]["department"] == "Registrar's Office"


@pytest.mark.parametrize("code, message", [(None, "Choose the form"), ("", "Choose the form"),
                                           ("NO-SUCH-FORM", "does not exist")])
def test_form_must_exist(auth_client, knowledge, code, message):
    resp = submit(auth_client, form_code=code, files={"form": (make_pdf(), "f.pdf")})
    assert resp.status_code == 400 and message in resp.get_json()["error"]


def test_inactive_form_is_not_accepted(app, auth_client, knowledge):
    from uniflow.models import UniversityForm
    with app.app_context():
        UniversityForm.query.filter_by(code="CERT-STUDY").one().is_active = False
        db.session.commit()
    assert submit(auth_client, form_code="CERT-STUDY", files={"form": (filled_form("CERT-STUDY", "pdf"), "f.pdf")}).status_code == 400


def test_constraint_file_size_limit(app, auth_client, knowledge, monkeypatch):
    monkeypatch.setitem(app.config, "MAX_FILE_SIZE", 1024)
    big = make_pdf(["x" * 60] * 40)
    assert len(big) > 1024
    resp = submit(auth_client, form_code="CERT-STUDY", files={"form": (big, "big.pdf")})
    assert resp.status_code == 413 and "maximum size" in resp.get_json()["error"]
    assert count(app, Request) == 0


def test_too_many_files_rejected(app, auth_client, knowledge, monkeypatch):
    monkeypatch.setattr(submissions, "MAX_ATTACHMENTS", 3)
    resp = submit(auth_client, form_code="CERT-STUDY", files={"form": (filled_form("CERT-STUDY", "pdf"), "f.pdf")},
                  extra=[(PNG, "a.png"), (PNG, "b.png"), (PNG, "c.png")])
    assert resp.status_code == 400 and "Too many files" in resp.get_json()["error"]
    assert count(app, Request) == 0


def test_empty_file_rejected(auth_client, knowledge):
    resp = submit(auth_client, form_code="CERT-STUDY", files={"form": (b"", "empty.pdf")})
    assert resp.status_code in (400,) and resp.get_json()["error"]


def test_unknown_slot_rejected(auth_client, knowledge):
    resp = submit(auth_client, files=leave_files(passport=(PNG, "p.png")))
    assert resp.status_code == 400 and "Unknown attachment slot" in resp.get_json()["error"]


def test_comment_length_limit(auth_client, knowledge):
    resp = submit(auth_client, files=leave_files(), comment="x" * 1001)
    assert resp.status_code == 400


def test_extra_documents_are_optional_and_kept(auth_client, knowledge):
    resp = submit(auth_client, files=leave_files(), extra=[(PNG, "benefit.png"), (make_pdf(), "note.pdf")])
    files = resp.get_json()["request"]["files"]
    assert [f["slot"] for f in files].count("extra") == 2


# ---------------------------------------------------------------------------
# Attaching documents from "My documents" (US2 integration)
# ---------------------------------------------------------------------------
def test_attach_from_my_documents_copies_the_file(app, auth_client, knowledge):
    doc = upload(auth_client, make_pdf(["Medical report", "Clinic No. 5"]), "medical.pdf").get_json()
    resp = submit(auth_client, files=leave_files(reason_proof=None), docs={"reason_proof": doc["id"]})
    assert resp.status_code == 201
    att = next(f for f in resp.get_json()["request"]["files"] if f["slot"] == "reason_proof")
    assert att["from_my_documents"] is True and att["filename"] == "medical.pdf"
    # deleting the original document does not change the submitted request
    auth_client.delete(f"/api/documents/{doc['id']}")
    with app.app_context():
        stored = RequestAttachment.query.filter_by(slot="reason_proof").one()
        assert stored.source_document_id is None and stored.file_data[:5] == b"%PDF-"


def test_cannot_attach_someone_elses_document(app, client, knowledge):
    owner = app.test_client()
    register(owner, email="owner@stu.sdu.edu.kz")
    doc = upload(owner, make_pdf(), "secret.pdf").get_json()
    register(client, email="thief@stu.sdu.edu.kz")
    resp = submit(client, files=leave_files(reason_proof=None), docs={"reason_proof": doc["id"]})
    assert resp.status_code == 400 and "not found" in resp.get_json()["error"]
    assert count(app, Request) == 0


def test_file_and_document_for_one_slot_is_ambiguous(auth_client, knowledge):
    doc = upload(auth_client, make_pdf(), "m.pdf").get_json()
    resp = submit(auth_client, files=leave_files(), docs={"reason_proof": doc["id"]})
    assert resp.status_code == 400 and "exactly one file" in resp.get_json()["error"]


# ---------------------------------------------------------------------------
# My requests: list, detail, download, isolation
# ---------------------------------------------------------------------------
def test_my_requests_list_and_detail(auth_client, knowledge):
    first = submit(auth_client, form_code="CERT-STUDY", files={"form": (filled_form("CERT-STUDY", "pdf"), "a.pdf")}).get_json()
    second = submit(auth_client, files=leave_files()).get_json()
    rows = auth_client.get("/api/requests").get_json()["requests"]
    assert [r["id"] for r in rows] == [second["request"]["id"], first["request"]["id"]]  # newest first
    assert rows[0]["attachments"] == 3
    detail = auth_client.get(f"/api/requests/{rows[0]['id']}").get_json()
    assert detail["number"] == second["request"]["number"] and len(detail["files"]) == 3


def test_download_attachment_returns_same_bytes(auth_client, knowledge):
    files = leave_files()
    req = submit(auth_client, files=files).get_json()["request"]
    f = next(x for x in req["files"] if x["slot"] == "reason_proof")
    resp = auth_client.get(f["download_url"])
    assert resp.status_code == 200 and resp.data == files["reason_proof"][0]
    assert resp.headers["Content-Type"] == "application/pdf"


def test_requests_are_private(app, auth_client, knowledge):
    req = submit(auth_client, files=leave_files()).get_json()["request"]
    other = app.test_client()
    register(other, email="other@stu.sdu.edu.kz")
    assert other.get("/api/requests").get_json()["requests"] == []
    assert other.get(f"/api/requests/{req['id']}").status_code == 404
    assert other.get(req["files"][0]["download_url"], headers={"Accept": "application/json"}).status_code == 404
    assert other.get("/api/requests/not-a-uuid").status_code == 404


def test_profile_shows_requests_summary(auth_client, knowledge):
    submit(auth_client, files=leave_files())
    summary = auth_client.get("/api/profile").get_json()["requests"]
    assert summary["total"] == 1 and summary["by_status"] == {"submitted": 1}
    assert summary["recent"][0]["form_code"] == "ACAD-LEAVE"


def test_requirements_endpoint_lists_slots(auth_client, knowledge):
    body = auth_client.get("/api/requests/requirements?form=acad-leave").get_json()
    assert [s["key"] for s in body["slots"]] == ["form", "reason_proof", "id_copy"]
    assert body["accepted_types"] == ["PDF", "DOCX", "JPG", "PNG"]
    assert auth_client.get("/api/requests/requirements?form=NOPE").status_code == 404


def test_forms_api_offers_online_submission(auth_client, knowledge):
    forms = auth_client.get("/api/forms").get_json()["forms"]
    leave = next(f for f in forms if f["code"] == "ACAD-LEAVE")
    assert leave["submit_url"] == "/requests/new?form=ACAD-LEAVE"
    assert [d["key"] for d in leave["required_documents"]] == ["reason_proof", "id_copy"]


def test_pages_render(auth_client, knowledge):
    html = auth_client.get("/requests").get_data(as_text=True)
    assert 'id="req-table"' in html and "My requests" in html
    html = auth_client.get("/requests/new?form=ACAD-LEAVE").get_data(as_text=True)
    assert 'data-form="ACAD-LEAVE"' in html and 'id="req-form"' in html


# ---------------------------------------------------------------------------
# Database rules
# ---------------------------------------------------------------------------
def test_database_rejects_unsupported_attachment_type(app, auth_client, knowledge):
    req_id = submit(auth_client, form_code="CERT-STUDY", files={"form": (filled_form("CERT-STUDY", "pdf"), "f.pdf")}).get_json()["request"]["id"]
    with app.app_context():
        db.session.add(RequestAttachment(request_id=__import__("uuid").UUID(req_id), slot="extra", label="x",
                                         original_filename="x.exe", mime_type="x", file_ext="exe", size_bytes=1,
                                         sha256="0" * 64, file_data=b"x"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_database_allows_one_file_per_required_slot(app, auth_client, knowledge):
    req_id = submit(auth_client, form_code="CERT-STUDY", files={"form": (filled_form("CERT-STUDY", "pdf"), "f.pdf")}).get_json()["request"]["id"]
    with app.app_context():
        db.session.add(RequestAttachment(request_id=__import__("uuid").UUID(req_id), slot="form", label="again",
                                         original_filename="g.pdf", mime_type="application/pdf", file_ext="pdf",
                                         size_bytes=1, sha256="0" * 64, file_data=b"x"))
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_request_numbers_are_unique_and_increasing(auth_client, knowledge):
    a = submit(auth_client, form_code="CERT-STUDY", files={"form": (filled_form("CERT-STUDY", "pdf"), "a.pdf")}).get_json()["request"]
    b = submit(auth_client, form_code="CERT-STUDY", files={"form": (filled_form("CERT-STUDY", "pdf"), "b.pdf")}).get_json()["request"]
    assert int(b["number"][4:]) > int(a["number"][4:])


def test_deleting_the_user_deletes_requests(app, auth_client, knowledge):
    submit(auth_client, files=leave_files())
    with app.app_context():
        db.session.delete(User.query.one())
        db.session.commit()
        assert Request.query.count() == 0 and RequestAttachment.query.count() == 0


# ---------------------------------------------------------------------------
# G/W/T
# ---------------------------------------------------------------------------
def test_gwt_request_submitted(auth_client, knowledge):
    # Given a logged-in student who has filled in the academic leave form
    # When they attach the form and the required documents and submit
    resp = submit(auth_client, files=leave_files())
    # Then the request is saved and a confirmation with its number is shown
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["request"]["number"] in body["message"]
    assert auth_client.get("/api/requests").get_json()["requests"][0]["status"] == "submitted"


def test_gwt_request_blocked_when_documents_missing(app, auth_client, knowledge):
    # Given a logged-in student; When a required document is not attached
    resp = submit(auth_client, files={"form": leave_files()["form"]})
    # Then the submission is blocked and the missing documents are listed
    assert resp.status_code == 400
    assert {m["key"] for m in resp.get_json()["missing"]} == {"reason_proof", "id_copy"}
    assert count(app, Request) == 0
