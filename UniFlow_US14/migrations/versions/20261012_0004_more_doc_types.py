"""more document types: regulation, order, contract, diploma, resume, letter,
syllabus, schedule, receipt, exam, study_material

Revision ID: 0004_more_doc_types
Revises: 0003_report_type
Create Date: 2026-10-12

Widens the doc_type check constraint on document_classifications.
"""
from alembic import op

revision = "0004_more_doc_types"
down_revision = "0003_report_type"
branch_labels = None
depends_on = None

CONSTRAINT = "ck_document_classifications_doc_type"
TABLE = "document_classifications"

OLD_TYPES = ("certificate", "application_form", "request", "transcript",
             "id_document", "internal_form", "report", "other")
ADDED = ("regulation", "order", "contract", "diploma", "resume", "letter",
         "syllabus", "schedule", "receipt", "exam", "study_material")
NEW_TYPES = OLD_TYPES[:-1] + ADDED + ("other",)


def _in(types):
    return "(" + ", ".join(f"'{t}'" for t in types) + ")"


def upgrade():
    op.drop_constraint(CONSTRAINT, TABLE, type_="check")
    op.create_check_constraint(CONSTRAINT, TABLE, "doc_type IN " + _in(NEW_TYPES))


def downgrade():
    # documents of the added types become "other" (which has no fields)
    op.execute("DELETE FROM extracted_fields WHERE document_id IN "
               f"(SELECT document_id FROM {TABLE} WHERE doc_type IN {_in(ADDED)})")
    op.execute(f"UPDATE {TABLE} SET doc_type = 'other' WHERE doc_type IN {_in(ADDED)}")
    op.drop_constraint(CONSTRAINT, TABLE, type_="check")
    op.create_check_constraint(CONSTRAINT, TABLE, "doc_type IN " + _in(OLD_TYPES))
