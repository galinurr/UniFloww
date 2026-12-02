"""US10 notifications + status history; US11 routing rules

Revision ID: 0008_routing_notifications
Revises: 0007_us7_us8_requests
Create Date: 2026-11-02

US9: university_forms.fields (template lines checked before submission)
US10: request_status_changes, notifications
US11: routing_rules; requests.routing_rule_id, requests.routing_reason
Rules and the GENERAL form are loaded by `flask seed`.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0008_routing_notifications"
down_revision = "0007_us7_us8_requests"
branch_labels = None
depends_on = None

STATUS = postgresql.ENUM(name="request_status", create_type=False)


def upgrade():
    # US9: template fields of each form, used by the completeness check
    op.add_column("university_forms",
                  sa.Column("fields", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")))
    op.create_table(
        "routing_rules",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("priority", sa.Integer, nullable=False),
        sa.Column("form_code", sa.String(40)),
        sa.Column("category", sa.String(30)),
        sa.Column("keywords", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("department_id", sa.Integer, sa.ForeignKey("departments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("form_code IS NOT NULL OR category IS NOT NULL OR jsonb_array_length(keywords) > 0",
                           name="ck_routing_rules_has_condition"),
    )
    op.add_column("requests", sa.Column("routing_rule_id", sa.Integer,
                                        sa.ForeignKey("routing_rules.id", ondelete="SET NULL")))
    op.add_column("requests", sa.Column("routing_reason", sa.String(300)))

    op.create_table(
        "request_status_changes",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("requests.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("old_status", STATUS),
        sa.Column("new_status", STATUS, nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("changed_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_request_status_changes_request_id", "request_status_changes", ["request_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("request_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("requests.id", ondelete="CASCADE")),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("action_required", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("emailed", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("read_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_notifications_user_created", "notifications", ["user_id", "created_at"])


def downgrade():
    op.drop_index("ix_notifications_user_created", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_request_status_changes_request_id", table_name="request_status_changes")
    op.drop_table("request_status_changes")
    op.drop_column("requests", "routing_reason")
    op.drop_column("requests", "routing_rule_id")
    op.drop_table("routing_rules")
    op.drop_column("university_forms", "fields")
