"""Index course ownership and the document-to-course join."""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.create_index("ix_courses_user_id", "courses", ["user_id"])
    op.create_index("ix_documents_course_id", "documents", ["course_id"])


def downgrade():
    op.drop_index("ix_documents_course_id", table_name="documents")
    op.drop_index("ix_courses_user_id", table_name="courses")
