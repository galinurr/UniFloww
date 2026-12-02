"""Rule-based classifier: robustness fixes (7 document types).

- long documents that mention many topics are not pushed to "other"
- English keywords match whole words only
- only the short first lines count as the title
- a tie between two types is not a decision
"""
import random

import pytest

from ai import rules
from ai.schema import DOC_TYPES

from .factories import APPLICATION_LINES, make_docx
from .helpers import upload


def long_application_text():
    random.seed(7)
    body = [
        "Attached are a certificate from the dean's office and a copy of the passport.",
        "My grade average and credit load are listed in the attached transcript.",
        "Please provide the decision by email; the request was discussed with my advisor.",
        "The approved by line will be signed by the head of the department.",
        "I would like to continue my studies after the leave.",
    ]
    return "\n".join(APPLICATION_LINES + [random.choice(body) for _ in range(450)])


def test_still_seven_types():
    assert DOC_TYPES == ("certificate", "application_form", "request", "transcript",
                         "id_document", "internal_form", "other")


def test_long_multi_topic_document_is_not_pushed_to_other():
    text = long_application_text()
    assert len(text.split()) > 5000
    result = rules.classify(text)
    assert result["type"] == "application_form" and result["confidence"] >= 0.5


def test_long_multi_topic_document_through_api(auth_client):
    body = upload(auth_client, make_docx(long_application_text().splitlines()), "long.docx").get_json()
    assert body["classification"]["type"] == "application_form"


@pytest.mark.parametrize("keyword, text, expected", [
    ("memo", "memory usage of the server", False),
    ("memo", "Internal memo No. 4", True),
    ("request", "two requests were sent", True),
    ("grade", "the gradebook is online", False),
    ("hereby certif*", "we hereby certify", True),
    ("справк", "выдать справку", True),
])
def test_keyword_word_boundaries(keyword, text, expected):
    assert bool(rules._kw_regex(keyword).search(text)) is expected


def test_only_short_first_lines_are_the_title():
    text = ("Notes\nThis long sentence in the body mentions a certificate and is clearly not the title "
            "of the document at all.")
    assert "certificate" not in rules.header_text(text)
    assert rules.header_text("CERTIFICATE OF ENROLLMENT\nbody") .startswith("certificate")


def test_tie_between_two_types_is_not_a_decision():
    assert rules.classify("Certificate\nTranscript")["confidence"] < 0.5
