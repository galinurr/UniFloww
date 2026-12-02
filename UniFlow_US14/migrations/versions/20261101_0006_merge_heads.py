"""merge the two migration branches created during the version split

Revision ID: 0006_merge_heads
Revises: 0005_seven_types, 0003_forms_assistant
Create Date: 2026-11-01

During the Oct 2026 split two archives each added a migration on top of
0002_verification:
  * 0003_report_type -> 0004_more_doc_types -> 0005_seven_types (doc types,
    ends with exactly the original seven types, i.e. schema-neutral)
  * 0003_forms_assistant (US6 forms catalogue, FAQ, assistant chat)

The two branches touch different tables, so this revision only joins the
heads. A database stamped at either branch tip upgrades cleanly to here.
"""

revision = "0006_merge_heads"
down_revision = ("0005_seven_types", "0003_forms_assistant")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
