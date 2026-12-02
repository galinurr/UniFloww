"""US15 Semantic Search Across Documents and Regulations.

As a student or applicant, I want to search university regulations, forms, and
my own documents using natural-language queries so that I can find relevant
information even when I do not know the exact terminology.

Part 1 tests the engine (ai/semantic.py) without a database, part 2 tests
GET /api/search and the /search page against the QATest scenarios:
  * successful semantic search       * query without exact terminology
  * no matching results              * empty query
  * unauthenticated user             * own documents only
"""
import pytest

from ai import semantic
from uniflow.cli import seed_departments
from uniflow.knowledge import seed_knowledge
from uniflow.knowledge_data import CATEGORIES, FAQ, FAQ_DETAILS, FORMS, REQUIRED_DOCUMENTS

from .helpers import register, upload_docx


# ---------------------------------------------------------------------------
# Part 1: the engine
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def index():
    entries = []
    for f in FORMS:
        item = {**f, "category": CATEGORIES[f["category"]],
                "required_documents": REQUIRED_DOCUMENTS.get(f["code"], [])}
        entries.append(semantic.form_entry(item))
    for e in FAQ:
        details = FAQ_DETAILS.get(e["code"], {})
        item = {**e, "category": CATEGORIES[e["category"]], "steps": details.get("steps", []),
                "documents": details.get("documents", [])}
        entries.append(semantic.regulation_entry(item))
    return semantic.Index(entries)


def top_codes(index, query, n=4):
    _info, hits = semantic.search(query, index)
    return [h["entry"].item["code"] for h in hits[:n]]


@pytest.mark.parametrize("query, expected", [
    # different wording from the source text -> semantically related result
    ("how do I extend my study deadline", {"ACAD-LEAVE", "RETAKE", "TUITION-INSTALL"}),
    ("can I pay later", {"TUITION-INSTALL"}),
    ("I want to postpone the exam", {"RETAKE"}),
    ("мне нужно продлить срок", {"ACAD-LEAVE", "RETAKE", "TUITION-INSTALL"}),
    ("я потерял студенческий", {"ID-DUPLICATE"}),
    ("how to get a proof that I study here", {"CERT-STUDY"}),
    ("помогите, у меня болезнь и я не могу учиться", {"ACAD-LEAVE"}),
    ("жатақханаға орналасу", {"DORM"}),
])
def test_query_without_exact_terminology_finds_related_items(index, query, expected):
    _info, hits = semantic.search(query, index)
    codes = {h["entry"].item["code"] for h in hits}
    assert expected <= {c.replace("FAQ-", "") for c in codes}, (query, codes)


def test_related_hit_is_marked_as_matched_by_meaning(index):
    _info, hits = semantic.search("how do I extend my study deadline", index)
    assert hits and all(h["match"] == "related" for h in hits[:3])


def test_exact_words_rank_first(index):
    for query in ("military office certificate", "справка для военкомата"):
        first_two = top_codes(index, query, 2)
        assert set(first_two) == {"MIL-CERT", "FAQ-MILITARY"}, first_two      # not the generic study certificate


def test_results_are_sorted_by_relevance_and_bounded(index):
    _info, hits = semantic.search("how do I get a certificate", index, limit=5)
    scores = [h["relevance"] for h in hits]
    assert scores == sorted(scores, reverse=True) and len(hits) <= 5
    assert all(0 < s <= 100 for s in scores)


@pytest.mark.parametrize("query", ["quantum chromodynamics lecture notes", "asdfgh qwerty", "bank loan",
                                   "рецепт борща", "I need a form"])
def test_unrelated_query_finds_nothing(index, query):
    assert semantic.search(query, index)[1] == []


def test_excerpt_is_a_short_marked_sentence(index):
    _info, hits = semantic.search("pay tuition in parts", index)
    hit = hits[0]
    assert 0 < len(hit["excerpt"]) <= semantic.EXCERPT_CHARS + 1
    assert "".join(p["text"] for p in hit["parts"]) == hit["excerpt"]
    assert any(p["hit"] for p in hit["parts"])


def test_long_document_is_split_into_passages_and_the_best_one_is_shown():
    text = ("Introduction to the course. " * 20 +
            "The tuition for the spring semester must be paid before the first of February. " +
            "Closing remarks about the library. " * 20)
    entries = semantic.document_entries({"id": "d1", "filename": "contract.docx", "text": text})
    assert len(entries) > 3
    _info, hits = semantic.search("when do I have to pay for studying", semantic.Index(entries))
    assert hits and "paid" in hits[0]["excerpt"].lower()
    assert len({h["entry"].item["id"] for h in hits}) == 1       # one result per document


# ---------------------------------------------------------------------------
# Part 2: API
# ---------------------------------------------------------------------------
@pytest.fixture
def knowledge(app):
    with app.app_context():
        seed_departments()
        seed_knowledge()


def search(client, q, **params):
    return client.get("/api/search", query_string={"q": q, **params})


def codes(body, kind=None):
    return [r.get("code") for r in body["results"] if kind in (None, r["type"])]


# Scenario: Successful semantic search ---------------------------------------
def test_natural_language_query_returns_regulations_and_forms_ranked(auth_client, knowledge):
    resp = search(auth_client, "how do I take a break from my studies")
    assert resp.status_code == 200
    body = resp.get_json()
    types = {r["type"] for r in body["results"]}
    assert {"form", "regulation"} <= types
    assert body["results"][0]["code"] in ("ACAD-LEAVE", "FAQ-ACAD-LEAVE")
    scores = [r["relevance"] for r in body["results"]]
    assert scores == sorted(scores, reverse=True)
    top = body["results"][0]
    assert top["title"] and top["excerpt"] and top["excerpt_parts"]
    assert body["counts"]["all"] == len(body["results"]) and body["message"] is None


def test_results_carry_what_the_page_needs(auth_client, knowledge):
    body = search(auth_client, "справка для военкомата").get_json()
    form = next(r for r in body["results"] if r["type"] == "form" and r["code"] == "MIL-CERT")
    assert form["file_url"] == f"/api/forms/{form['id']}/file" and form["submit_url"] == "/requests/new?form=MIL-CERT"
    reg = next(r for r in body["results"] if r["type"] == "regulation")
    assert reg["steps"] and reg["forms"] and reg["forms"][0]["submit_url"].startswith("/requests/new?form=")


# Scenario: Query without exact terminology ------------------------------------
def test_query_with_different_wording_returns_related_results(auth_client, knowledge):
    body = search(auth_client, "how do I extend my study deadline").get_json()
    found = set(codes(body))
    assert {"ACAD-LEAVE", "RETAKE", "TUITION-INSTALL"} <= found
    assert all(r["match"] == "related" for r in body["results"][:3])
    assert "Postponement / extension" in body["understood"]["concepts"]


def test_russian_and_kazakh_queries(auth_client, knowledge):
    assert "ID-DUPLICATE" in codes(search(auth_client, "потерял студенческий билет").get_json())
    assert "DORM" in codes(search(auth_client, "жатақханаға орналасу").get_json())


# Scenario: No matching results --------------------------------------------------
@pytest.mark.parametrize("query", ["quantum chromodynamics lecture notes", "рецепт борща"])
def test_no_matching_results_shows_a_message(auth_client, knowledge, query):
    resp = search(auth_client, query)
    body = resp.get_json()
    assert resp.status_code == 200 and body["results"] == []
    assert body["message"].startswith("No results found") and query in body["message"]
    assert body["counts"] == {"all": 0, "form": 0, "regulation": 0, "document": 0}


def test_query_of_filler_words_asks_for_more_words(auth_client, knowledge):
    body = search(auth_client, "I need a form").get_json()
    assert body["results"] == [] and "more words" in body["message"]


# Scenario: Empty query ----------------------------------------------------------
@pytest.mark.parametrize("q", ["", "   ", "\t \n"])
def test_empty_query_is_rejected_with_a_validation_message(auth_client, knowledge, q):
    resp = search(auth_client, q)
    assert resp.status_code == 400
    assert "enter a query" in resp.get_json()["error"]


def test_missing_query_parameter_is_rejected(auth_client, knowledge):
    assert auth_client.get("/api/search").status_code == 400


def test_too_long_query_and_bad_parameters(auth_client, knowledge):
    assert search(auth_client, "a" * 501).status_code == 400
    assert search(auth_client, "transcript", type="movies").status_code == 400
    assert search(auth_client, "transcript", limit="many").status_code == 400


# Unauthenticated user ---------------------------------------------------------------
def test_search_requires_login(client, knowledge):
    resp = search(client, "transcript")
    assert resp.status_code == 401 and resp.get_json()["error"] == "Not authenticated."


def test_search_page_redirects_to_login_and_renders_for_users(client, auth_client, knowledge):
    anonymous = client.application.test_client()
    resp = anonymous.get("/search")
    assert resp.status_code == 302 and "/login" in resp.headers["Location"]
    page = auth_client.get("/search")
    assert page.status_code == 200
    html = page.data.decode()
    assert 'id="sx-form"' in html and "search.js" in html and "Smart search" in html
    assert "COMING SOON" not in html
    assert auth_client.get("/static/search.js").status_code == 200


# Own documents -------------------------------------------------------------------------
LEASE = ["Dormitory contract", "The student agrees to pay the housing fee for the autumn semester.",
         "The room must be vacated at the end of the contract."]


def test_own_uploaded_documents_appear_in_results(app, auth_client, knowledge):
    assert upload_docx(auth_client, LEASE, "dorm-contract.docx").status_code == 201
    body = search(auth_client, "where do I live during the autumn semester").get_json()
    docs = [r for r in body["results"] if r["type"] == "document"]
    assert docs and docs[0]["filename"] == "dorm-contract.docx"
    assert docs[0]["open_url"].startswith("/app?doc=") and docs[0]["excerpt"]
    assert body["counts"]["document"] == len(docs)
    assert "DORM" in codes(body)                                  # public forms are found too


def test_documents_of_other_users_are_never_returned(app, auth_client, knowledge):
    assert upload_docx(auth_client, LEASE, "dorm-contract.docx").status_code == 201
    other = app.test_client()
    register(other, email="other@stu.sdu.edu.kz")
    body = search(other, "dormitory contract housing fee autumn semester").get_json()
    assert [r for r in body["results"] if r["type"] == "document"] == []
    assert body["counts"]["document"] == 0
    assert "dorm-contract.docx" not in str(body)


def test_type_filter_keeps_counts_of_all_types(auth_client, knowledge):
    everything = search(auth_client, "tuition installments").get_json()
    only_forms = search(auth_client, "tuition installments", type="form").get_json()
    assert only_forms["results"] and {r["type"] for r in only_forms["results"]} == {"form"}
    assert only_forms["counts"] == everything["counts"]
    assert search(auth_client, "tuition installments", type="document").get_json()["results"] == []


def test_inactive_items_are_hidden(app, auth_client, knowledge):
    from uniflow.extensions import db
    from uniflow.models import FaqEntry, UniversityForm
    with app.app_context():
        UniversityForm.query.filter_by(code="DORM").one().is_active = False
        FaqEntry.query.filter_by(code="FAQ-DORM").one().is_active = False
        db.session.commit()
    assert "DORM" not in codes(search(auth_client, "dormitory").get_json())


def test_limit_is_respected(auth_client, knowledge):
    body = search(auth_client, "application certificate request", limit=3).get_json()
    assert len(body["results"]) <= 3


def test_document_page_can_be_opened_from_a_result_link(auth_client, knowledge):
    html = auth_client.get("/app").data.decode()
    assert "script.js" in html
    js = auth_client.get("/static/script.js").data.decode()
    assert "URLSearchParams" in js and "'doc'" in js


def test_related_results_explain_why_they_matched(auth_client, knowledge):
    body = search(auth_client, "how do I extend my study deadline").get_json()
    related = [r for r in body["results"] if r["match"] == "related"]
    assert related and all(r["why"] for r in related)
