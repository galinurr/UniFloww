"""US7 follow-ups + documents/steps; US8 requests

Revision ID: 0007_us7_us8_requests
Revises: 0006_merge_heads
Create Date: 2026-11-02

US7
- faq_entries.documents / faq_entries.steps (JSONB lists shown under answers)
- assistant_messages.context_source (FAQ code a follow-up was answered from)
US8
- university_forms.required_documents (JSONB: supporting documents per form)
- request_status enum, request_number_seq
- requests (one submitted form), request_attachments (files in BYTEA)
The data for the new JSONB columns is loaded by `flask seed`.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0007_us7_us8_requests"
down_revision = "0006_merge_heads"
branch_labels = None
depends_on = None

STATUSES = ("submitted", "in_review", "needs_info", "approved", "rejected")
EMPTY_LIST = sa.text("'[]'::jsonb")


def upgrade():
    # --- US7 -------------------------------------------------------------
    op.add_column("faq_entries", sa.Column("documents", postgresql.JSONB, nullable=False, server_default=EMPTY_LIST))
    op.add_column("faq_entries", sa.Column("steps", postgresql.JSONB, nullable=False, server_default=EMPTY_LIST))
    op.add_column("assistant_messages", sa.Column("context_source", sa.String(40)))

    # --- US8 -------------------------------------------------------------
    op.add_column("university_forms",
                  sa.Column("required_documents", postgresql.JSONB, nullable=False, server_default=EMPTY_LIST))

    status = postgresql.ENUM(*STATUSES, name="request_status")
    status.create(op.get_bind(), checkfirst=True)
    op.execute("CREATE SEQUENCE IF NOT EXISTS request_number_seq")

    op.create_table(
        "requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("number", sa.BigInteger, nullable=False, unique=True,
                  server_default=sa.text("nextval('request_number_seq')")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("form_id", sa.Integer, sa.ForeignKey("university_forms.id", ondelete="SET NULL")),
        sa.Column("form_code", sa.String(40), nullable=False),
        sa.Column("form_title", sa.String(200), nullable=False),
        sa.Column("department_id", sa.Integer, sa.ForeignKey("departments.id", ondelete="SET NULL")),
        sa.Column("status", postgresql.ENUM(*STATUSES, name="request_status", create_type=False), nullable=False),
        sa.Column("comment", sa.Text),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("char_length(comment) <= 1000", name="ck_requests_comment_length"),
    )
    op.create_index("ix_requests_user_submitted", "requests", ["user_id", "submitted_at"])

    op.create_table(
        "request_attachments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("requests.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("slot", sa.String(40), nullable=False),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("file_ext", sa.String(10), nullable=False),
        sa.Column("size_bytes", sa.Integer, nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("file_data", sa.LargeBinary, nullable=False),
        sa.Column("source_document_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("documents.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("size_bytes > 0", name="ck_request_attachments_size_positive"),
        sa.CheckConstraint("file_ext IN ('pdf', 'docx', 'jpg', 'png')", name="ck_request_attachments_file_ext"),
    )
    op.create_index("uq_request_attachments_slot", "request_attachments", ["request_id", "slot"], unique=True,
                    postgresql_where=sa.text("slot <> 'extra'"))


def downgrade():
    op.drop_index("uq_request_attachments_slot", table_name="request_attachments")
    op.drop_table("request_attachments")
    op.drop_index("ix_requests_user_submitted", table_name="requests")
    op.drop_table("requests")
    op.execute("DROP SEQUENCE IF EXISTS request_number_seq")
    postgresql.ENUM(name="request_status").drop(op.get_bind(), checkfirst=True)
    op.drop_column("university_forms", "required_documents")
    op.drop_column("assistant_messages", "context_source")
    op.drop_column("faq_entries", "steps")
    op.drop_column("faq_entries", "documents")
