"""US6 search and assistant logic without the database (ai/search.py,
ai/assistant.py on the prepared data from uniflow/knowledge_data.py)."""
import pytest

from ai import assistant, service
from ai.llm import AIProviderError
from ai.search import has_meaningful_words, search_faq, search_forms, words_match
from uniflow.knowledge_data import FAQ, FORMS

FAQ_ITEMS = [{**e} for e in FAQ]


def top_form(query):
    found = search_forms(query, FORMS)
    return found[0][0]["code"] if found else None


def top_faq(query):
    found = search_faq(query, FAQ_ITEMS)
    return found[0][0]["code"] if found else None


class FakeLLM:
    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, 0

    def answer_question(self, question, entries):
        self.calls += 1
        if self.error:
            raise self.error
        return self.answer


@pytest.fixture
def no_llm(monkeypatch):
    monkeypatch.setattr(service, "get_llm_provider", lambda: None)


def use_llm(monkeypatch, fake):
    monkeypatch.setattr(service, "get_llm_provider", lambda: fake)
    return fake


# ---------------------------------------------------------------------------
# Task 1: dataset
# ---------------------------------------------------------------------------
def test_dataset_has_10_to_15_forms_with_required_fields():
    assert 10 <= len(FORMS) <= 15
    codes = [f["code"] for f in FORMS]
    assert len(codes) == len(set(codes))
    for f in FORMS:
        assert f["title"] and f["description"] and f["category"]
        # every form has an office, except the free-form application routed by content (US11)
        assert f["department"] or f["code"] == "GENERAL"
        assert len(f["keywords"]) >= 3


def test_knowledge_base_has_10_to_15_entries_linked_to_existing_forms():
    assert 10 <= len(FAQ) <= 15
    form_codes = {f["code"] for f in FORMS}
    for e in FAQ:
        assert e["question"].endswith("?") or e["question"].endswith(".")
        assert e["answer"] and e["keywords"]
        assert set(e["forms"]) <= form_codes


# ---------------------------------------------------------------------------
# Task 2: search logic
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("query, code", [
    ("I need to take a break from my studies", "ACAD-LEAVE"),
    ("академический отпуск", "ACAD-LEAVE"),
    ("академ", "ACAD-LEAVE"),
    ("мне нужна справка с места учебы для визы", "CERT-STUDY"),
    ("official transcript with my GPA", "TRANSCRIPT"),
    ("хочу перевестись на другую специальность", "TRANSFER"),
    ("место в общежитии", "DORM"),
    ("маған жатақхана керек", "DORM"),
    ("отсрочка от армии", "MIL-CERT"),
    ("завалил экзамен, нужна пересдача", "RETAKE"),
    ("pay tuition in installments", "TUITION-INSTALL"),
    ("потерял студенческий билет", "ID-DUPLICATE"),
    ("документы для поступления, я абитуриент", "ADMISSION"),
])
def test_description_finds_the_right_form(query, code):
    assert top_form(query) == code


def test_word_endings_match_but_different_words_do_not():
    assert words_match("справку", "справка")
    assert words_match("общежития", "общежитие")
    assert not words_match("transfer", "transcript")
    assert not words_match("id", "idea")


@pytest.mark.parametrize("query", ["what is the weather in Almaty", "best pizza recipe", "qwertyuiop"])
def test_unrelated_query_finds_nothing(query):
    assert search_forms(query, FORMS) == []


def test_filler_only_query_has_no_meaningful_words():
    assert not has_meaningful_words("I need a form")
    assert not has_meaningful_words("мне нужна форма")
    assert has_meaningful_words("мне нужна справка")


def test_results_are_limited_and_sorted():
    found = search_forms("справка", FORMS, limit=3)
    assert len(found) <= 3
    scores = [info["score"] for _, info in found]
    assert scores == sorted(scores, reverse=True)


# ---------------------------------------------------------------------------
# Task 5: assistant (rules)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("question, code", [
    ("How do I take academic leave?", "FAQ-ACAD-LEAVE"),
    ("Как получить справку с места учебы?", "FAQ-CERT-STUDY"),
    ("Что делать, если завалил экзамен?", "FAQ-RETAKE"),
    ("Жатақханаға қалай орналасамын?", "FAQ-DORM"),
    ("What documents do I need for admission?", "FAQ-ADMISSION"),
])
def test_rules_answer_comes_from_the_matching_entry(no_llm, question, code):
    res = assistant.answer(question, FAQ_ITEMS)
    entry = next(e for e in FAQ if e["code"] == code)
    assert res["status"] == assistant.STATUS_ANSWERED
    assert res["sources"] == [code]
    assert res["answer"] == entry["answer"]
    assert res["method"] == "rules"


def test_off_topic_question(no_llm):
    res = assistant.answer("What is the weather in Almaty tomorrow?", FAQ_ITEMS)
    assert res["status"] == assistant.STATUS_OFF_TOPIC
    assert res["answer"] == assistant.OFF_TOPIC_MESSAGE
    assert res["sources"] == []


def test_university_question_without_entry_is_no_answer(no_llm):
    res = assistant.answer("When is the library open on Sunday?", FAQ_ITEMS)
    assert res["status"] == assistant.STATUS_NO_ANSWER
    assert res["answer"] == assistant.NO_ANSWER_MESSAGE


def test_empty_question_is_rejected(no_llm):
    with pytest.raises(ValueError):
        assistant.answer("   ", FAQ_ITEMS)


# ---------------------------------------------------------------------------
# Task 5: assistant (LLM, validated, with fallback)
# ---------------------------------------------------------------------------
def test_llm_answer_is_used_when_grounded(monkeypatch):
    text = "Заполните заявление на академический отпуск и сдайте его в деканат."
    fake = use_llm(monkeypatch, FakeLLM({"in_scope": True, "answer": text, "sources": ["FAQ-ACAD-LEAVE"]}))
    res = assistant.answer("Как взять академ?", FAQ_ITEMS)
    assert fake.calls == 1
    assert res == {"status": "answered", "answer": text, "sources": ["FAQ-ACAD-LEAVE"],
                   "related": res["related"], "method": "llm", "context": None}
    assert "FAQ-ACAD-LEAVE" not in res["related"]


@pytest.mark.parametrize("raw", [
    {"in_scope": True, "answer": "Go to the Dean's Office.", "sources": ["FAQ-DOES-NOT-EXIST"]},
    {"in_scope": True, "answer": "Go to the Dean's Office.", "sources": []},
    {"in_scope": True, "answer": "It takes 3 days and costs 5000 tenge.", "sources": ["FAQ-ACAD-LEAVE"]},
    {"answer": "no in_scope flag"},
    ["not", "an", "object"],
])
def test_invalid_llm_answer_falls_back_to_rules(monkeypatch, raw):
    use_llm(monkeypatch, FakeLLM(raw))
    res = assistant.answer("How do I take academic leave?", FAQ_ITEMS)
    assert res["method"] == "rules"
    assert res["sources"] == ["FAQ-ACAD-LEAVE"]


def test_llm_error_falls_back_to_rules(monkeypatch):
    use_llm(monkeypatch, FakeLLM(error=AIProviderError("timeout")))
    res = assistant.answer("How do I take academic leave?", FAQ_ITEMS)
    assert res["method"] == "rules" and res["status"] == "answered"


def test_llm_cannot_hide_an_entry_the_rules_found(monkeypatch):
    use_llm(monkeypatch, FakeLLM({"in_scope": False}))
    res = assistant.answer("How do I take academic leave?", FAQ_ITEMS)
    assert res["status"] == "answered" and res["method"] == "rules"


def test_llm_off_topic_is_reported(monkeypatch):
    use_llm(monkeypatch, FakeLLM({"in_scope": False}))
    res = assistant.answer("Write me a poem about the sea", FAQ_ITEMS)
    assert res["status"] == "off_topic" and res["method"] == "llm"
    assert res["answer"] == assistant.OFF_TOPIC_MESSAGE
