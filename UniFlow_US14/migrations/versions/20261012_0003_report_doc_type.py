"""add the "report" document type

Revision ID: 0003_report_type
Revises: 0002_verification
Create Date: 2026-10-12

Widens the doc_type check constraint on document_classifications.
"""
from alembic import op

revision = "0003_report_type"
down_revision = "0002_verification"
branch_labels = None
depends_on = None

CONSTRAINT = "ck_document_classifications_doc_type"
TABLE = "document_classifications"

OLD_TYPES = ("certificate", "application_form", "request", "transcript",
             "id_document", "internal_form", "other")
NEW_TYPES = ("certificate", "application_form", "request", "transcript",
             "id_document", "internal_form", "report", "other")


def _check(types):
    return "doc_type IN (" + ", ".join(f"'{t}'" for t in types) + ")"


def upgrade():
    op.drop_constraint(CONSTRAINT, TABLE, type_="check")
    op.create_check_constraint(CONSTRAINT, TABLE, _check(NEW_TYPES))


def downgrade():
    # reports become "other" again so the old constraint can be restored
    op.execute("DELETE FROM extracted_fields WHERE document_id IN "
               f"(SELECT document_id FROM {TABLE} WHERE doc_type = 'report')")
    op.execute(f"UPDATE {TABLE} SET doc_type = 'other' WHERE doc_type = 'report'")
    op.drop_constraint(CONSTRAINT, TABLE, type_="check")
    op.create_check_constraint(CONSTRAINT, TABLE, _check(OLD_TYPES))
