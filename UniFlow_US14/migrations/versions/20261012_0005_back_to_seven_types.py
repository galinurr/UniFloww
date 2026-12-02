"""back to the original seven document types

Revision ID: 0005_seven_types
Revises: 0004_more_doc_types
Create Date: 2026-10-12

The team decided to keep the original seven types. Revisions 0003/0004 stay in
the history (databases may already have them applied); this revision narrows
the doc_type check constraint again. Documents classified with a removed type
become "other", and their extracted fields are removed ("other" has none).
"""
from alembic import op

revision = "0005_seven_types"
down_revision = "0004_more_doc_types"
branch_labels = None
depends_on = None

CONSTRAINT = "ck_document_classifications_doc_type"
TABLE = "document_classifications"

SEVEN = ("certificate", "application_form", "request", "transcript",
         "id_document", "internal_form", "other")
REMOVED = ("report", "regulation", "order", "contract", "diploma", "resume", "letter",
           "syllabus", "schedule", "receipt", "exam", "study_material")


def _in(types):
    return "(" + ", ".join(f"'{t}'" for t in types) + ")"


def upgrade():
    op.execute("DELETE FROM extracted_fields WHERE document_id IN "
               f"(SELECT document_id FROM {TABLE} WHERE doc_type IN {_in(REMOVED)})")
    op.execute(f"UPDATE {TABLE} SET doc_type = 'other' WHERE doc_type IN {_in(REMOVED)}")
    op.drop_constraint(CONSTRAINT, TABLE, type_="check")
    op.create_check_constraint(CONSTRAINT, TABLE, "doc_type IN " + _in(SEVEN))


def downgrade():
    op.drop_constraint(CONSTRAINT, TABLE, type_="check")
    op.create_check_constraint(CONSTRAINT, TABLE, "doc_type IN " + _in(SEVEN[:-1] + REMOVED + ("other",)))
