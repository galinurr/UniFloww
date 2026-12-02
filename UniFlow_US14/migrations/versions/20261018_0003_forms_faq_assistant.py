"""US6: forms catalogue, procedures knowledge base, assistant chat

Revision ID: 0003_forms_assistant
Revises: 0002_verification
Create Date: 2026-10-18

- university_forms (link or file stored in BYTEA, keywords JSONB)
- faq_entries (question/answer, keywords, linked form codes)
- assistant_messages (chat history per user)
The data itself is loaded by `flask seed` from uniflow/knowledge_data.py.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_forms_assistant"
down_revision = "0002_verification"
branch_labels = None
depends_on = None

ai_method = postgresql.ENUM("rules", "llm", name="ai_method", create_type=False)


def upgrade():
    op.create_table(
        "university_forms",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("keywords", postgresql.JSONB, nullable=False),
        sa.Column("department_id", sa.Integer, sa.ForeignKey("departments.id", ondelete="SET NULL")),
        sa.Column("url", sa.String(500)),
        sa.Column("file_name", sa.String(255)),
        sa.Column("file_mime", sa.String(100)),
        sa.Column("file_data", sa.LargeBinary),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("url IS NOT NULL OR file_data IS NOT NULL", name="ck_university_forms_link_or_file"),
        sa.CheckConstraint("(file_data IS NULL) = (file_name IS NULL)", name="ck_university_forms_file_name"),
    )

    op.create_table(
        "faq_entries",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("category", sa.String(40), nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("answer", sa.Text, nullable=False),
        sa.Column("keywords", postgresql.JSONB, nullable=False),
        sa.Column("form_codes", postgresql.JSONB, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "assistant_messages",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("status", sa.String(20)),
        sa.Column("sources", postgresql.JSONB, nullable=False),
        sa.Column("related", postgresql.JSONB, nullable=False),
        sa.Column("method", ai_method),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_assistant_messages_role"),
        sa.CheckConstraint("status IS NULL OR status IN ('answered', 'no_answer', 'off_topic')",
                           name="ck_assistant_messages_status"),
    )
    op.create_index("ix_assistant_messages_user_created", "assistant_messages", ["user_id", "created_at"])


def downgrade():
    op.drop_index("ix_assistant_messages_user_created", table_name="assistant_messages")
    op.drop_table("assistant_messages")
    op.drop_table("faq_entries")
    op.drop_table("university_forms")
