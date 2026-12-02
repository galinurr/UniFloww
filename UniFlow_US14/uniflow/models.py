"""Database schema (PostgreSQL). Keep in sync with migrations/versions/."""
import enum
import uuid

from sqlalchemy import func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import deferred

from ai.schema import DOC_TYPES
from .extensions import db


class UserRole(str, enum.Enum):
    student = "student"
    applicant = "applicant"
    staff = "staff"
    admin = "admin"


SELF_REGISTER_ROLES = (UserRole.student.value, UserRole.applicant.value)


class DocumentStatus(str, enum.Enum):
    uploaded = "uploaded"
    processed = "processed"
    failed = "failed"


class FieldState(str, enum.Enum):
    ok = "ok"
    missing = "missing"
    unclear = "unclear"
    corrected = "corrected"


class AIMethod(str, enum.Enum):
    rules = "rules"
    llm = "llm"


# Enum types are bound to the metadata, so a type shared by several tables
# (ai_method) is created once by create_all() / dropped once by drop_all().
user_role_enum = db.Enum(UserRole, name="user_role", metadata=db.metadata)
document_status_enum = db.Enum(DocumentStatus, name="document_status", metadata=db.metadata)
field_state_enum = db.Enum(FieldState, name="field_state", metadata=db.metadata)
ai_method_enum = db.Enum(AIMethod, name="ai_method", metadata=db.metadata)

DOC_TYPES_SQL = ", ".join(f"'{t}'" for t in DOC_TYPES)


class User(db.Model):
    __tablename__ = "users"
    __table_args__ = (
        db.CheckConstraint("email = lower(email)", name="ck_users_email_lower"),
        db.Index("ix_users_email", "email", unique=True),
    )

    id = db.Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                   server_default=text("gen_random_uuid()"))
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(254), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(user_role_enum, nullable=False, default=UserRole.student)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())
    # NULL until the user enters the code sent to the mailbox; such accounts cannot log in.
    email_verified_at = db.Column(db.DateTime(timezone=True))
    # NULL until the user finishes (or skips) the welcome tour.
    onboarded_at = db.Column(db.DateTime(timezone=True))

    documents = db.relationship("Document", back_populates="user",
                                cascade="all, delete-orphan", passive_deletes=True)
    verification = db.relationship("EmailVerification", back_populates="user", uselist=False,
                                   cascade="all, delete-orphan", passive_deletes=True)

    @property
    def is_verified(self):
        return self.email_verified_at is not None

    def to_dict(self):
        return {
            "id": str(self.id),
            "full_name": self.full_name,
            "email": self.email,
            "role": self.role.value,
            "email_verified": self.is_verified,
            "onboarded": self.onboarded_at is not None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class EmailVerification(db.Model):
    """One active 6-digit code per user. Only an HMAC of the code is stored."""
    __tablename__ = "email_verifications"
    __table_args__ = (
        db.UniqueConstraint("user_id", name="uq_email_verifications_user_id"),
        db.CheckConstraint("attempts >= 0", name="ck_email_verifications_attempts"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    code_hash = db.Column(db.String(64), nullable=False)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    sent_at = db.Column(db.DateTime(timezone=True), nullable=False)

    user = db.relationship("User", back_populates="verification")


class Department(db.Model):
    """Prepared for US11 (routing) and US14 (workflow rules); seeded only."""
    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    code = db.Column(db.String(20), nullable=False, unique=True)


class Document(db.Model):
    __tablename__ = "documents"
    __table_args__ = (
        db.CheckConstraint("size_bytes > 0", name="ck_documents_size_positive"),
        db.CheckConstraint("file_ext IN ('pdf', 'docx')", name="ck_documents_file_ext"),
        db.Index("ix_documents_user_id", "user_id"),
    )

    id = db.Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                   server_default=text("gen_random_uuid()"))
    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(100), nullable=False)
    file_ext = db.Column(db.String(10), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    # The original file lives in the database (BYTEA). Deferred: lists never load it.
    file_data = deferred(db.Column(db.LargeBinary, nullable=False))
    status = db.Column(document_status_enum, nullable=False, default=DocumentStatus.uploaded)
    error_message = db.Column(db.Text)
    extracted_text = deferred(db.Column(db.Text))
    reviewed_at = db.Column(db.DateTime(timezone=True))
    uploaded_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())

    user = db.relationship("User", back_populates="documents")
    classification = db.relationship("DocumentClassification", back_populates="document", uselist=False,
                                     cascade="all, delete-orphan", passive_deletes=True)
    fields = db.relationship("ExtractedField", back_populates="document", order_by="ExtractedField.id",
                             cascade="all, delete-orphan", passive_deletes=True)
    summary = db.relationship("DocumentSummary", back_populates="document", uselist=False,
                              cascade="all, delete-orphan", passive_deletes=True)


class DocumentClassification(db.Model):
    __tablename__ = "document_classifications"
    __table_args__ = (
        db.UniqueConstraint("document_id", name="uq_document_classifications_document_id"),
        db.CheckConstraint(f"doc_type IN ({DOC_TYPES_SQL})", name="ck_document_classifications_doc_type"),
        db.CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_document_classifications_confidence"),
    )

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(UUID(as_uuid=True), db.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    doc_type = db.Column(db.String(32), nullable=False)
    confidence = db.Column(db.Float, nullable=False)
    method = db.Column(ai_method_enum, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())

    document = db.relationship("Document", back_populates="classification")


class ExtractedField(db.Model):
    __tablename__ = "extracted_fields"
    __table_args__ = (
        db.UniqueConstraint("document_id", "field_name", name="uq_extracted_fields_document_field"),
        # US4: a missing field can never carry a value -> nothing can be invented
        db.CheckConstraint("state <> 'missing' OR value IS NULL", name="ck_extracted_fields_missing_is_null"),
    )

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(UUID(as_uuid=True), db.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    field_name = db.Column(db.String(64), nullable=False)
    value = db.Column(db.Text)
    state = db.Column(field_state_enum, nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now(),
                           onupdate=func.now())

    document = db.relationship("Document", back_populates="fields")

    def to_dict(self):
        return {"name": self.field_name, "value": self.value, "state": self.state.value}


class DocumentSummary(db.Model):
    __tablename__ = "document_summaries"
    __table_args__ = (
        db.UniqueConstraint("document_id", name="uq_document_summaries_document_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(UUID(as_uuid=True), db.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    bullets = db.Column(JSONB, nullable=False)
    method = db.Column(ai_method_enum, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())

    document = db.relationship("Document", back_populates="summary")

    def to_dict(self):
        return {
            "bullets": self.bullets,
            "method": self.method.value,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ---------------------------------------------------------------------------
# US6: forms catalogue, procedures knowledge base, assistant chat
# ---------------------------------------------------------------------------
class UniversityForm(db.Model):
    """A university form a student can download (task 1 of US6).
    Filled by `flask seed` from uniflow/knowledge_data.py."""
    __tablename__ = "university_forms"
    __table_args__ = (
        # every form must be reachable: an external link or a stored file
        db.CheckConstraint("url IS NOT NULL OR file_data IS NOT NULL", name="ck_university_forms_link_or_file"),
        db.CheckConstraint("(file_data IS NULL) = (file_name IS NULL)", name="ck_university_forms_file_name"),
    )

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), nullable=False, unique=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(40), nullable=False)
    keywords = db.Column(JSONB, nullable=False, default=list)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id", ondelete="SET NULL"))
    url = db.Column(db.String(500))
    file_name = db.Column(db.String(255))
    file_mime = db.Column(db.String(100))
    file_data = deferred(db.Column(db.LargeBinary))
    # US8: supporting documents a request for this form must include, besides the
    # completed form itself: [{"key": "id_copy", "label": "Copy of your ID card"}, ...]
    required_documents = db.Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    # US9: the fill-in lines of the template (besides the common header and the date)
    fields = db.Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    is_active = db.Column(db.Boolean, nullable=False, default=True, server_default=text("true"))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now(),
                           onupdate=func.now())

    department = db.relationship("Department")


class FaqEntry(db.Model):
    """A question and answer about a university procedure (task 4 of US6).
    `form_codes` links the answer to the forms it mentions."""
    __tablename__ = "faq_entries"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), nullable=False, unique=True)
    category = db.Column(db.String(40), nullable=False)
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=False)
    keywords = db.Column(JSONB, nullable=False, default=list)
    form_codes = db.Column(JSONB, nullable=False, default=list)
    # US7: what to bring and what to do — shown as two lists under every answer
    documents = db.Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    steps = db.Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    is_active = db.Column(db.Boolean, nullable=False, default=True, server_default=text("true"))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now(),
                           onupdate=func.now())

    def as_search_item(self):
        return {"code": self.code, "category": self.category, "question": self.question,
                "answer": self.answer, "keywords": self.keywords or [],
                "documents": self.documents or [], "steps": self.steps or []}


class AssistantMessage(db.Model):
    """Chat history with the AI assistant, one row per message."""
    __tablename__ = "assistant_messages"
    __table_args__ = (
        db.CheckConstraint("role IN ('user', 'assistant')", name="ck_assistant_messages_role"),
        db.CheckConstraint("status IS NULL OR status IN ('answered', 'no_answer', 'off_topic')",
                           name="ck_assistant_messages_status"),
        db.Index("ix_assistant_messages_user_created", "user_id", "created_at"),
    )

    id = db.Column(db.BigInteger, primary_key=True)
    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role = db.Column(db.String(10), nullable=False)
    content = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20))          # assistant messages only
    sources = db.Column(JSONB, nullable=False, default=list)   # FAQ codes
    related = db.Column(JSONB, nullable=False, default=list)   # FAQ codes
    method = db.Column(ai_method_enum)          # assistant messages only
    # US7: FAQ code of the earlier answer this follow-up question was answered from
    context_source = db.Column(db.String(40))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())


# ---------------------------------------------------------------------------
# US8: requests (a completed form + supporting documents sent to an office)
# ---------------------------------------------------------------------------
class RequestStatus(str, enum.Enum):
    """US8 creates requests as `submitted`; the other statuses are used by
    US10 (notifications) and US13 (staff processing)."""
    submitted = "submitted"
    in_review = "in_review"
    needs_info = "needs_info"
    approved = "approved"
    rejected = "rejected"


request_status_enum = db.Enum(RequestStatus, name="request_status", metadata=db.metadata)
request_number_seq = db.Sequence("request_number_seq", metadata=db.metadata)

ATTACHMENT_EXTS = ("pdf", "docx", "jpg", "png")
ATTACHMENT_EXTS_SQL = ", ".join(f"'{e}'" for e in ATTACHMENT_EXTS)


class Request(db.Model):
    __tablename__ = "requests"
    __table_args__ = (
        db.CheckConstraint("char_length(comment) <= 1000", name="ck_requests_comment_length"),
        db.Index("ix_requests_user_submitted", "user_id", "submitted_at"),
    )

    id = db.Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                   server_default=text("gen_random_uuid()"))
    # Human-readable number shown to the student ("REQ-000042").
    number = db.Column(db.BigInteger, request_number_seq, nullable=False, unique=True,
                       server_default=request_number_seq.next_value())
    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    form_id = db.Column(db.Integer, db.ForeignKey("university_forms.id", ondelete="SET NULL"))
    # Snapshot: the request still reads correctly if the form is renamed or removed.
    form_code = db.Column(db.String(40), nullable=False)
    form_title = db.Column(db.String(200), nullable=False)
    # US11: chosen automatically by the routing rules when the request is submitted.
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id", ondelete="SET NULL"))
    routing_rule_id = db.Column(db.Integer, db.ForeignKey("routing_rules.id", ondelete="SET NULL"))
    routing_reason = db.Column(db.String(300))
    status = db.Column(request_status_enum, nullable=False, default=RequestStatus.submitted)
    comment = db.Column(db.Text)
    submitted_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now(),
                           onupdate=func.now())

    form = db.relationship("UniversityForm")
    department = db.relationship("Department")
    routing_rule = db.relationship("RoutingRule")
    history = db.relationship("RequestStatusChange", back_populates="request",
                              order_by="RequestStatusChange.id", cascade="all, delete-orphan", passive_deletes=True)
    attachments = db.relationship("RequestAttachment", back_populates="request", order_by="RequestAttachment.id",
                                  cascade="all, delete-orphan", passive_deletes=True)

    @property
    def display_number(self):
        return f"REQ-{self.number:06d}" if self.number is not None else None


class RequestAttachment(db.Model):
    """One file of a request: the completed form (slot "form"), a required
    supporting document (slot = its key) or an optional extra file (slot
    "extra"). The bytes are copied into the row, so the request does not
    change if the user later deletes the source document."""
    __tablename__ = "request_attachments"
    __table_args__ = (
        db.CheckConstraint("size_bytes > 0", name="ck_request_attachments_size_positive"),
        db.CheckConstraint(f"file_ext IN ({ATTACHMENT_EXTS_SQL})", name="ck_request_attachments_file_ext"),
        # one file per required slot; any number of extras
        db.Index("uq_request_attachments_slot", "request_id", "slot", unique=True,
                 postgresql_where=text("slot <> 'extra'")),
    )

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(UUID(as_uuid=True), db.ForeignKey("requests.id", ondelete="CASCADE"), nullable=False)
    slot = db.Column(db.String(40), nullable=False)
    label = db.Column(db.String(200), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(100), nullable=False)
    file_ext = db.Column(db.String(10), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    file_data = deferred(db.Column(db.LargeBinary, nullable=False))
    source_document_id = db.Column(UUID(as_uuid=True), db.ForeignKey("documents.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())

    request = db.relationship("Request", back_populates="attachments")


# ---------------------------------------------------------------------------
# US11: routing rules (edited by administrators in US14)
# ---------------------------------------------------------------------------
class RoutingRule(db.Model):
    __tablename__ = "routing_rules"
    __table_args__ = (
        db.CheckConstraint("form_code IS NOT NULL OR category IS NOT NULL OR jsonb_array_length(keywords) > 0",
                           name="ck_routing_rules_has_condition"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    priority = db.Column(db.Integer, nullable=False, default=100)
    form_code = db.Column(db.String(40))
    category = db.Column(db.String(30))
    keywords = db.Column(JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb"))
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id", ondelete="CASCADE"), nullable=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True, server_default=text("true"))
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now(),
                           onupdate=func.now())

    department = db.relationship("Department")

    def as_rule(self):
        return {"id": self.id, "name": self.name, "priority": self.priority, "form_code": self.form_code,
                "category": self.category, "keywords": self.keywords or [],
                "department": self.department.code, "active": self.is_active}


# ---------------------------------------------------------------------------
# US10: status history and notifications
# ---------------------------------------------------------------------------
class RequestStatusChange(db.Model):
    __tablename__ = "request_status_changes"

    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(UUID(as_uuid=True), db.ForeignKey("requests.id", ondelete="CASCADE"), nullable=False,
                           index=True)
    old_status = db.Column(request_status_enum)          # NULL for the first entry (submission)
    new_status = db.Column(request_status_enum, nullable=False)
    note = db.Column(db.Text)
    changed_by = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())

    request = db.relationship("Request", back_populates="history")
    author = db.relationship("User")


class Notification(db.Model):
    __tablename__ = "notifications"
    __table_args__ = (db.Index("ix_notifications_user_created", "user_id", "created_at"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(UUID(as_uuid=True), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    request_id = db.Column(UUID(as_uuid=True), db.ForeignKey("requests.id", ondelete="CASCADE"))
    kind = db.Column(db.String(30), nullable=False)       # request_submitted | status_changed
    title = db.Column(db.String(200), nullable=False)
    body = db.Column(db.Text, nullable=False)
    action_required = db.Column(db.Boolean, nullable=False, default=False, server_default=text("false"))
    emailed = db.Column(db.Boolean, nullable=False, default=False, server_default=text("false"))
    read_at = db.Column(db.DateTime(timezone=True))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())

    request = db.relationship("Request")
