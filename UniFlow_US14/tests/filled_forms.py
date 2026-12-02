"""Completed forms for tests (US8/US9): the lines of the UniFlow template,
filled in with sample values."""
from uniflow.knowledge import template_fields
from uniflow.knowledge_data import FORMS

from .factories import make_docx, make_pdf

SAMPLE = {
    "Full name": "Aigerim Sadykova",
    "Student ID": "220103001",
    "ID number": "040506500123",
    "Faculty / program, course (year)": "Engineering, 2nd year",
    "Phone": "+7 701 123 45 67",
    "Email": "aigerim@stu.sdu.edu.kz",
    "Number of copies": "2",
    "Date": "01.11.2026",
}
BLANK = "________________________"


def form_lines(code, values=None, skip=(), blank=(), signed=True):
    item = next(f for f in FORMS if f["code"] == code)
    values = dict(values or {})
    lines = ["To: the responsible office", item["title"].upper(), item["description"]]
    for label in template_fields(item["category"], item.get("fields")):
        if label in skip:
            continue
        value = "" if label in blank else values.get(label, SAMPLE.get(label, "Sample answer"))
        lines.append(f"{label}: {value or BLANK}")
    date = "" if "Date" in blank else values.get("Date", SAMPLE["Date"])
    lines.append(f"Date: {date or '__________'}        Signature: {'A. Sadykova' if signed else '__________'}")
    lines.append(f"{code} · sample data")
    return lines


def filled_form(code, fmt="docx", **kw):
    lines = form_lines(code, **kw)
    return make_pdf(lines) if fmt == "pdf" else make_docx(lines)
