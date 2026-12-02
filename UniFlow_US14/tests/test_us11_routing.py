"""US11 Automatically Route Request.

As a student or applicant, I want my submitted request to be automatically
directed to the appropriate university department so that it can be
processed by the responsible department.
Precondition: the user has filled in the request form and is ready to submit.
"""
import io

import pytest

from ai.routing import keyword_hits, route
from uniflow.cli import seed_departments
from uniflow.extensions import db
from uniflow.knowledge import routing_rule_data, seed_knowledge
from uniflow.knowledge_data import DEFAULT_ROUTE, FORMS, ROUTING_RULES
from uniflow.models import Request, RoutingRule

from .filled_forms import filled_form

GENERAL = {"code": "GENERAL", "category": "general", "department": None}
RULES = [dict(r, id=i, active=True) for i, r in enumerate(routing_rule_data(), 1)]


# ---------------------------------------------------------------------------
# Router (offline)
# ---------------------------------------------------------------------------
def test_every_form_has_a_route():
    for f in FORMS:
        spec = {"code": f["code"], "category": f["category"], "department": f["department"]}
        decision = route(spec, "", RULES, DEFAULT_ROUTE)
        assert decision["department"] == (f["department"] or DEFAULT_ROUTE), f["code"]


@pytest.mark.parametrize("text, department", [
    ("I would like a room in the dormitory", "DORM"),
    ("Прошу предоставить место в общежитии", "DORM"),
    ("Жатақханадан орын беруіңізді сұраймын", "DORM"),
    ("Please refund my tuition payment", "FIN"),
    ("Прошу перенести экзамен по математике", "ACAD"),
    ("I need a deferment from the army", "MIL"),
    ("I forgot the password of my portal account", "IT"),
    ("Please explain the weather tomorrow", DEFAULT_ROUTE),
])
def test_general_application_is_routed_by_content(text, department):
    assert route(GENERAL, text, RULES, DEFAULT_ROUTE)["department"] == department


def test_keyword_rule_beats_lower_priority_rules():
    decision = route(GENERAL, "dormitory and tuition payment", RULES, DEFAULT_ROUTE)
    assert decision["department"] == "DORM" and decision["rule"]["name"] == "General: housing"
    assert decision["reason"].startswith("matched words:")


def test_inactive_rule_is_skipped():
    rules = [dict(r, active=False) if r["name"] == "General: housing" else r for r in RULES]
    assert route(GENERAL, "dormitory", rules, DEFAULT_ROUTE)["department"] == DEFAULT_ROUTE


def test_category_rule_is_the_fallback_for_a_form_without_office():
    spec = {"code": "NEW-FORM", "category": "finance", "department": None}
    decision = route(spec, "", RULES, DEFAULT_ROUTE)
    assert decision["department"] == "FIN" and "finance" in decision["reason"]


def test_no_rule_means_default_office():
    decision = route({"code": "X", "category": "unknown"}, "", RULES, DEFAULT_ROUTE)
    assert decision == {"department": "REG", "rule": None, "matched": [],
                        "reason": "no rule matched, sent to the default office"}


def test_keywords_match_word_endings_and_phrases():
    assert keyword_hits("общежитии", ["общежитие"]) == ["общежитие"]
    assert keyword_hits("my student id card", ["student id"]) == ["student id"]
    assert keyword_hits("studentid", ["student id"]) == []


def test_rule_data_is_consistent():
    names = [r["name"] for r in routing_rule_data()]
    assert len(names) == len(set(names))
    assert {r["department"] for r in ROUTING_RULES} <= {"ADM", "REG", "DEAN", "ACAD", "FIN", "DORM", "MIL", "IT"}


# ---------------------------------------------------------------------------
# API (PostgreSQL)
# ---------------------------------------------------------------------------
@pytest.fixture
def knowledge(app):
    with app.app_context():
        seed_departments()
        seed_knowledge()


def submit_general(client, request_text, comment=None):
    data = {"form_code": "GENERAL",
            "file:form": (io.BytesIO(filled_form("GENERAL", values={"Request text": request_text})), "app.docx")}
    if comment:
        data["comment"] = comment
    return client.post("/api/requests", data=data, content_type="multipart/form-data")


def test_seed_creates_rules(app, knowledge):
    with app.app_context():
        assert RoutingRule.query.count() == len(routing_rule_data())
        seed_knowledge()                                   # idempotent
        assert RoutingRule.query.count() == len(routing_rule_data())


def test_scenario_request_routed_to_responsible_office(auth_client, knowledge):
    resp = submit_general(auth_client, "Прошу предоставить место в общежитии на весенний семестр")
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["request"]["department"] == "Student Housing"
    assert body["request"]["routing"]["rule"] == "General: housing"
    assert "Student Housing (matched words: общежитие)" in body["message"]


def test_comment_is_used_for_routing_too(auth_client, knowledge):
    body = submit_general(auth_client, "Please help me", comment="It is about my tuition contract").get_json()
    assert body["request"]["department"] == "Finance and Accounting"


def test_unclear_request_goes_to_the_default_office(auth_client, knowledge):
    body = submit_general(auth_client, "Hello, I have a question").get_json()
    assert body["request"]["department"] == "Registrar's Office"
    assert body["request"]["routing"]["reason"] == "no rule matched, sent to the default office"


def test_specific_form_goes_to_its_office(auth_client, knowledge):
    data = {"form_code": "TUITION-INSTALL",
            "file:form": (io.BytesIO(filled_form("TUITION-INSTALL")), "install.docx")}
    body = auth_client.post("/api/requests", data=data, content_type="multipart/form-data").get_json()
    assert body["request"]["department"] == "Finance and Accounting"
    assert body["request"]["routing"]["reason"] == "the office responsible for this form"


def test_changed_rule_changes_routing(app, auth_client, knowledge):
    with app.app_context():
        rule = RoutingRule.query.filter_by(name="General: housing").one()
        rule.is_active = False
        db.session.commit()
    body = submit_general(auth_client, "I need a room in the dormitory").get_json()
    assert body["request"]["department"] == "Registrar's Office"


def test_routing_is_saved_with_the_request(app, auth_client, knowledge):
    submit_general(auth_client, "Please move my exam to another day")
    with app.app_context():
        req = Request.query.one()
        assert req.department.code == "ACAD" and req.routing_rule.name == "General: exams"
        assert req.routing_reason.startswith("matched words:")


def test_check_shows_where_the_request_will_go(auth_client, knowledge):
    data = {"form_code": "GENERAL",
            "file:form": (io.BytesIO(filled_form("GENERAL", values={"Request text": "refund of payment"})),
                          "app.docx")}
    body = auth_client.post("/api/requests/check", data=data, content_type="multipart/form-data").get_json()
    assert body["route"]["department"] == "Finance and Accounting"
