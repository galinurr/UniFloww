"""US6: load the prepared forms and FAQ (uniflow/knowledge_data.py) into
PostgreSQL and read them back for search.

`seed_knowledge()` is idempotent: rows are matched by `code`, changed rows
are updated, rows whose code disappeared from the data file are deactivated
(never deleted, so old chat messages keep pointing at something). Each form
gets a generated DOCX template stored in `university_forms.file_data`.
"""
import io

from .extensions import db
from .knowledge_data import CATEGORIES, DEFAULT_ROUTE, FAQ, FAQ_DETAILS, FORMS, REQUIRED_DOCUMENTS, ROUTING_RULES
from .models import Department, FaqEntry, RoutingRule, UniversityForm

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SAMPLE_NOTE = ("Sample form prepared for the UniFlow demo. Check the current version with the office "
               "before submitting.")
COMMON_FIELDS = ["Full name", "Student ID", "Faculty / program, course (year)", "Phone", "Email"]


def category_label(code):
    return CATEGORIES.get(code, code.replace("_", " ").title())


# ---------------------------------------------------------------------------
# DOCX template
# ---------------------------------------------------------------------------
def template_fields(category, fields):
    """The fill-in lines of a form template, without Date / Signature."""
    common = COMMON_FIELDS if category != "admission" else ["Full name", "ID number", "Phone", "Email"]
    return common + list(fields or [])


def form_labels(form):
    """US9: every line the completed form must have (model or dict)."""
    category = form["category"] if isinstance(form, dict) else form.category
    fields = form.get("fields") if isinstance(form, dict) else form.fields
    return template_fields(category, fields) + ["Date"]


def build_form_docx(form, department_name=None):
    """A simple fill-in template: addressee, title, blank lines, signature."""
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    d = docx.Document()
    d.core_properties.title = form["title"]
    d.core_properties.author = "UniFlow"

    head = d.add_paragraph()
    head.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    head.add_run(f"To: {department_name or 'the responsible office'}\nSDU University")

    title = d.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run(form["title"].upper())
    run.bold = True

    d.add_paragraph(form["description"])
    for label in template_fields(form["category"], form.get("fields")):
        d.add_paragraph(f"{label}: ________________________________________")
    d.add_paragraph("")
    d.add_paragraph("Date: ____________________        Signature: ____________________")
    note = d.add_paragraph()
    note_run = note.add_run(f"{form['code']} · {SAMPLE_NOTE}")
    note_run.italic = True

    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Seed
# ---------------------------------------------------------------------------
def seed_knowledge():
    """Upsert forms and FAQ entries. Returns (forms_count, faq_count).
    Run after the departments are seeded so forms can reference them."""
    departments = {d.code: d for d in Department.query.all()}

    existing = {f.code: f for f in UniversityForm.query.all()}
    for item in FORMS:
        dep = departments.get(item["department"])
        form = existing.pop(item["code"], None) or UniversityForm(code=item["code"])
        form.title = item["title"]
        form.description = item["description"]
        form.category = item["category"]
        form.keywords = list(item["keywords"])
        form.department_id = dep.id if dep else None
        form.url = item.get("url")
        form.file_name = f"{item['code'].lower()}.docx"
        form.file_mime = DOCX_MIME
        form.file_data = build_form_docx(item, dep.name if dep else None)
        form.required_documents = [dict(d) for d in REQUIRED_DOCUMENTS.get(item["code"], [])]
        form.fields = list(item.get("fields") or [])
        form.is_active = True
        db.session.add(form)
    for stale in existing.values():
        stale.is_active = False

    existing = {e.code: e for e in FaqEntry.query.all()}
    for item in FAQ:
        entry = existing.pop(item["code"], None) or FaqEntry(code=item["code"])
        entry.category = item["category"]
        entry.question = item["question"]
        entry.answer = item["answer"]
        entry.keywords = list(item["keywords"])
        entry.form_codes = list(item.get("forms") or [])
        details = FAQ_DETAILS.get(item["code"], {})
        entry.documents = list(details.get("documents") or [])
        entry.steps = list(details.get("steps") or [])
        entry.is_active = True
        db.session.add(entry)
    for stale in existing.values():
        stale.is_active = False

    db.session.flush()
    seed_routing_rules(departments)
    db.session.commit()
    return len(FORMS), len(FAQ)


def routing_rule_data():
    """US11: the configured rules plus one rule per form that has an office."""
    rules = [dict(r) for r in ROUTING_RULES]
    for item in FORMS:
        if item.get("department"):
            rules.append({"name": f"Form: {item['code']}", "priority": 50, "form_code": item["code"],
                          "department": item["department"]})
    return rules


def seed_routing_rules(departments=None):
    """Insert missing defaults while preserving administrator configuration."""
    departments = departments or {d.code: d for d in Department.query.all()}
    existing = {r.name: r for r in RoutingRule.query.all()}
    for item in routing_rule_data():
        dep = departments.get(item["department"])
        if dep is None:
            continue
        if item["name"] in existing:
            continue
        rule = RoutingRule(name=item["name"])
        rule.priority = item["priority"]
        rule.form_code = item.get("form_code")
        rule.category = item.get("category")
        rule.keywords = list(item.get("keywords") or [])
        rule.department_id = dep.id
        rule.is_active = True
        db.session.add(rule)
    if DEFAULT_ROUTE not in departments:
        raise RuntimeError(f"Default routing department {DEFAULT_ROUTE} is not seeded.")


# ---------------------------------------------------------------------------
# Read helpers
# ---------------------------------------------------------------------------
def active_forms():
    return (UniversityForm.query.filter_by(is_active=True)
            .order_by(UniversityForm.category, UniversityForm.title).all())


def active_faq():
    return FaqEntry.query.filter_by(is_active=True).order_by(FaqEntry.id).all()


def form_search_item(form):
    """Plain dict for ai/search.py (keeps the ORM object under 'obj')."""
    return {"code": form.code, "title": form.title, "description": form.description,
            "category": category_label(form.category), "keywords": form.keywords or [], "obj": form}


def form_dict(form):
    return {
        "id": form.id,
        "code": form.code,
        "title": form.title,
        "description": form.description,
        "category": form.category,
        "category_label": category_label(form.category),
        "department": form.department.name if form.department else None,
        "url": form.url,
        "file_name": form.file_name,
        "file_url": f"/api/forms/{form.id}/file" if form.file_name else None,
        "required_documents": list(form.required_documents or []),
        "submit_url": f"/requests/new?form={form.code}",
    }
