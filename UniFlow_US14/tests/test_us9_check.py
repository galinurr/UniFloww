"""US9 Check Missing Information.

As a student or applicant, I want the system to identify missing required
information before submission so that I can correct my request.
Precondition: the request has been completed.

Pure checks of ai/form_check.py first, then the API (PostgreSQL):
  POST /api/requests/check  -> every problem at once, nothing saved
  POST /api/requests        -> 422 with the same issues if the form is incomplete
"""
import io

import pytest

from ai.form_check import check_form, parse_fields
from uniflow.cli import seed_departments
from uniflow.knowledge import seed_knowledge
from uniflow.models import Request

from .factories import make_pdf
from .filled_forms import filled_form, form_lines
from .helpers import count

LABELS = ["Full name", "Student ID", "Phone", "Email", "Reason for academic leave", "Benefit category (if any)",
          "Date"]
SPEC = {"code": "ACAD-LEAVE", "title": "Application for academic leave", "labels": LABELS}
CODES = ["ACAD-LEAVE", "DORM", "CERT-STUDY"]
JPG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64


def text(**values):
    base = {"Full name": "Aigerim Sadykova", "Student ID": "220103001", "Phone": "+7 701 123 45 67",
            "Email": "a@stu.sdu.edu.kz", "Reason for academic leave": "Medical treatment",
            "Benefit category (if any)": "", "Date": "01.11.2026"}
    base.update(values)
    lines = ["APPLICATION FOR ACADEMIC LEAVE"]
    for k, v in base.items():
        if v is None:
            continue
        if k == "Date":
            lines.append(f"Date: {v or '_____'}      Signature: A. Sadykova")
        else:
            lines.append(f"{k}: {v or '__________'}")
    lines.append("ACAD-LEAVE · sample")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Rules of the check (offline)
# ---------------------------------------------------------------------------
def test_complete_form_has_no_issues():
    r = check_form(text(), SPEC, CODES, "Aigerim Sadykova")
    assert r["recognized"] and r["issues"] == [] and r["warnings"] == []
    assert r["fields"]["Student ID"] == "220103001"


def test_empty_required_field_is_reported():
    r = check_form(text(**{"Reason for academic leave": ""}), SPEC, CODES)
    assert r["issues"] == [{"type": "missing_field", "field": "Reason for academic leave",
                            "message": "“Reason for academic leave” is empty."}]


def test_line_removed_from_the_form_is_reported():
    r = check_form(text(Phone=None), SPEC, CODES)
    assert r["issues"][0]["field"] == "Phone" and "missing from the form" in r["issues"][0]["message"]


def test_optional_field_may_stay_empty():
    assert check_form(text(), SPEC, CODES)["fields"]["Benefit category (if any)"] is None
    assert check_form(text(), SPEC, CODES)["issues"] == []


@pytest.mark.parametrize("field, value", [
    ("Email", "aigerim-at-mail"), ("Phone", "12345"), ("Student ID", "abc"), ("Date", "tomorrow"),
])
def test_wrong_format_is_reported(field, value):
    r = check_form(text(**{field: value}), SPEC, CODES)
    assert [i["type"] for i in r["issues"]] == ["invalid_field"] and r["issues"][0]["field"] == field


def test_another_forms_template_is_rejected():
    r = check_form("APPLICATION FOR A DORMITORY PLACE\nFull name: A\nDORM · sample", SPEC, CODES)
    assert r["issues"][0]["type"] == "wrong_form" and "DORM" in r["issues"][0]["message"]


def test_unsigned_form_and_other_name_give_warnings_only():
    t = text().replace("Signature: A. Sadykova", "Signature: ________")
    r = check_form(t, SPEC, CODES, "Dana Applicant")
    assert r["issues"] == [] and len(r["warnings"]) == 2


def test_unreadable_or_foreign_form_is_not_blocked():
    assert check_form(None, SPEC, CODES)["issues"] == []
    foreign = check_form("Заявление\nПрошу предоставить академический отпуск", SPEC, CODES)
    assert foreign["issues"] == [] and not foreign["recognized"] and foreign["warnings"]


def test_values_after_underscores_and_on_one_line_are_read():
    fields = parse_fields("Full name: ____Aigerim___\nDate: 01.11.2026   Signature: AS", ["Full name", "Date"])
    assert fields["Full name"].strip("_ ") == "Aigerim" and fields["Date"] == "01.11.2026"
    assert fields["Signature"] == "AS"


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
@pytest.fixture
def knowledge(app):
    with app.app_context():
        seed_departments()
        seed_knowledge()


def post(client, url, form=None, reason=b"%PDF", id_copy=True, code="ACAD-LEAVE", fmt="docx"):
    data = {"form_code": code}
    if form is not None:
        data["file:form"] = (io.BytesIO(form), f"form.{fmt}")
    if code == "ACAD-LEAVE":
        if reason:
            data["file:reason_proof"] = (io.BytesIO(make_pdf(["Medical report"])), "medical.pdf")
        if id_copy:
            data["file:id_copy"] = (io.BytesIO(JPG), "id.jpg")
    return client.post(url, data=data, content_type="multipart/form-data")


def test_script_complete_request_is_ready(auth_client, knowledge):
    body = post(auth_client, "/api/requests/check", filled_form("ACAD-LEAVE")).get_json()
    assert body["ready"] is True and body["issues"] == []
    assert body["route"]["department"] == "Dean's Office"


def test_script_missing_field_is_shown_before_submission(app, auth_client, knowledge):
    form = filled_form("ACAD-LEAVE", blank=("Reason for academic leave",))
    body = post(auth_client, "/api/requests/check", form).get_json()
    assert body["ready"] is False
    assert body["issues"] == [{"type": "missing_field", "slot": "form", "field": "Reason for academic leave",
                               "message": "“Reason for academic leave” is empty."}]
    assert count(app, Request) == 0          # the check never saves


def test_script_missing_document_and_field_reported_together(auth_client, knowledge):
    form = filled_form("ACAD-LEAVE", blank=("Phone",))
    body = post(auth_client, "/api/requests/check", form, id_copy=False).get_json()
    assert [i["type"] for i in body["issues"]] == ["missing_document", "missing_field"]
    assert body["issues"][0]["slot"] == "id_copy"


def test_script_incomplete_form_blocks_submission(app, auth_client, knowledge):
    form = filled_form("ACAD-LEAVE", values={"Email": "not-an-email"}, blank=("Student ID",))
    resp = post(auth_client, "/api/requests", form)
    assert resp.status_code == 422
    body = resp.get_json()
    assert body["error"].startswith("Some required information in the form is missing or wrong")
    assert {i["field"] for i in body["issues"]} == {"Student ID", "Email"}
    assert count(app, Request) == 0


def test_script_corrected_form_is_submitted(auth_client, knowledge):
    assert post(auth_client, "/api/requests", filled_form("ACAD-LEAVE", blank=("Phone",))).status_code == 422
    resp = post(auth_client, "/api/requests", filled_form("ACAD-LEAVE"))
    assert resp.status_code == 201


def test_blank_template_downloaded_from_uniflow_is_blocked(auth_client, knowledge):
    template = auth_client.get(next(f["file_url"] for f in auth_client.get("/api/forms").get_json()["forms"]
                                    if f["code"] == "ACAD-LEAVE")).data
    body = post(auth_client, "/api/requests/check", template).get_json()
    assert body["ready"] is False and len(body["issues"]) >= 5


def test_pdf_form_is_checked_too(auth_client, knowledge):
    body = post(auth_client, "/api/requests/check",
                filled_form("ACAD-LEAVE", "pdf", blank=("Reason for academic leave",)), fmt="pdf").get_json()
    assert body["issues"][0]["field"] == "Reason for academic leave"


def test_wrong_form_attached_is_reported(auth_client, knowledge):
    body = post(auth_client, "/api/requests/check", filled_form("DORM")).get_json()
    assert body["issues"][0]["type"] == "wrong_form"


def test_photo_of_the_form_gives_a_warning_not_a_block(auth_client, knowledge):
    resp = post(auth_client, "/api/requests", JPG, fmt="jpg")
    assert resp.status_code == 201
    assert any("could not be read" in w for w in resp.get_json()["warnings"])


def test_check_requires_login(client, knowledge):
    assert post(client, "/api/requests/check", filled_form("ACAD-LEAVE")).status_code == 401


def test_check_page_has_the_button(auth_client, knowledge):
    html = auth_client.get("/requests/new?form=ACAD-LEAVE").get_data(as_text=True)
    assert 'id="check-btn"' in html and 'id="check-box"' in html


def test_form_lines_helper_matches_template_fields():
    assert any(line.startswith("Reason for academic leave:") for line in form_lines("ACAD-LEAVE"))
