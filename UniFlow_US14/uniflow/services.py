"""Document processing pipeline: text extraction -> US3 classification ->
US4 field extraction, and US5 summaries. The original file (file_data) is
only ever read here, never written."""
import logging
from datetime import datetime, timezone

import ai
from ai.schema import FALLBACK_TYPE, SUMMARY_MIN_BULLETS

from .files import UnreadableDocument, extract_text
from .models import (
    AIMethod,
    DocumentClassification,
    DocumentStatus,
    DocumentSummary,
    ExtractedField,
    FieldState,
)

OTHER_MESSAGE = ("We could not determine the document type, so it was marked as \"Other\". "
                 "No category was guessed.")
UNREADABLE_MESSAGE = "Classification failed: the document has no readable text."


log = logging.getLogger(__name__)


class PipelineError(Exception):
    """A processing step was called out of order."""


class SummaryError(Exception):
    """US5: a summary could not be generated. Carries the user-facing message
    and the HTTP status; the previous summary (if any) is left untouched."""

    def __init__(self, message, status):
        super().__init__(message)
        self.message = message
        self.status = status


SUMMARY_FAILED_MESSAGE = "Summary generation failed. Please try again later."
SUMMARY_TOO_SHORT_MESSAGE = ("A summary cannot be generated: the document does not contain enough "
                             f"readable text for {SUMMARY_MIN_BULLETS} key points.")


def classify_document(doc):
    """US3. Unreadable documents get type 'other' with confidence 0."""
    try:
        text = extract_text(doc.file_data, doc.file_ext)
    except UnreadableDocument as exc:
        doc.status = DocumentStatus.failed
        doc.error_message = str(exc)
        doc.extracted_text = None
        doc.classification = DocumentClassification(doc_type=FALLBACK_TYPE, confidence=0.0, method=AIMethod.rules)
        return doc.classification

    doc.extracted_text = text
    result, method = ai.run("classify", text)
    doc.classification = DocumentClassification(
        doc_type=result["type"], confidence=result["confidence"], method=AIMethod(method)
    )
    return doc.classification


def extract_fields(doc):
    """US4. Runs only after a classification exists."""
    if doc.classification is None:
        raise PipelineError("Extraction can only run after the document has been classified.")
    if doc.status == DocumentStatus.failed or not doc.extracted_text:
        return []
    fields, _method = ai.run("extract", doc.extracted_text, doc.classification.doc_type)
    doc.fields = [
        ExtractedField(field_name=name, value=item["value"], state=FieldState(item["state"]))
        for name, item in fields.items()
    ]
    return doc.fields


def process_document(doc):
    """Full pipeline right after upload."""
    classify_document(doc)
    extract_fields(doc)
    if doc.status != DocumentStatus.failed:
        doc.status = DocumentStatus.processed
        doc.error_message = None


def summarize_document(doc):
    """US5. Caller has already checked that extracted text exists.

    The bullets are computed first and only then written, so a failure never
    deletes or half-overwrites an existing summary. The original file is not
    touched: only extracted_text is read."""
    try:
        bullets, method = ai.run("summarize", doc.extracted_text)
    except Exception as exc:  # both the LLM and the rule-based provider failed
        log.exception("Summary generation failed for document %s", doc.id)
        raise SummaryError(SUMMARY_FAILED_MESSAGE, 503) from exc
    if len(bullets) < SUMMARY_MIN_BULLETS:
        raise SummaryError(SUMMARY_TOO_SHORT_MESSAGE, 422)

    if doc.summary is None:
        doc.summary = DocumentSummary(bullets=bullets, method=AIMethod(method))
    else:
        doc.summary.bullets = bullets
        doc.summary.method = AIMethod(method)
        doc.summary.created_at = datetime.now(timezone.utc)
    return doc.summary


def classification_message(doc):
    c = doc.classification
    if c is None:
        return None
    if doc.status == DocumentStatus.failed:
        return UNREADABLE_MESSAGE
    if c.doc_type == FALLBACK_TYPE:
        return OTHER_MESSAGE
    return None
