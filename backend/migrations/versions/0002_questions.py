"""Questions: answers with their retrieval candidates, citations, timings and usage.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

question_status = postgresql.ENUM(
    "queued",
    "retrieving",
    "generating",
    "answered",
    "failed",
    name="question_status",
    create_type=False,
)
chunk_strategy = postgresql.ENUM("fixed", "structure", name="chunk_strategy", create_type=False)


def upgrade() -> None:
    question_status.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "questions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "document_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("strategy", chunk_strategy, nullable=False),
        sa.Column("status", question_status, nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("citations", postgresql.JSONB(), nullable=False),
        sa.Column("invalid_citations", postgresql.JSONB(), nullable=False),
        sa.Column("retrieval", postgresql.JSONB(), nullable=False),
        sa.Column("timings", postgresql.JSONB(), nullable=False),
        sa.Column("usage", postgresql.JSONB(), nullable=False),
        sa.Column("provider", sa.String(32)),
        sa.Column("model", sa.String(128)),
        sa.Column("error", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_questions_document_created", "questions", ["document_id", "created_at"])


def downgrade() -> None:
    op.drop_table("questions")
    question_status.drop(op.get_bind(), checkfirst=True)
