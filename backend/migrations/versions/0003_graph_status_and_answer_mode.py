"""Graph build status per document, and the answer mode of each question.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

graph_status = postgresql.ENUM(
    "pending", "building", "ready", "failed", "skipped", name="graph_status", create_type=False
)
answer_mode = postgresql.ENUM(
    "vector", "graph_local", "graph_global", name="answer_mode", create_type=False
)


def upgrade() -> None:
    bind = op.get_bind()
    graph_status.create(bind, checkfirst=True)
    answer_mode.create(bind, checkfirst=True)
    op.add_column(
        "documents",
        sa.Column("graph_status", graph_status, nullable=False, server_default="pending"),
    )
    op.alter_column("documents", "graph_status", server_default=None)
    op.add_column(
        "questions",
        sa.Column("mode", answer_mode, nullable=False, server_default="vector"),
    )
    op.alter_column("questions", "mode", server_default=None)


def downgrade() -> None:
    op.drop_column("questions", "mode")
    op.drop_column("documents", "graph_status")
    bind = op.get_bind()
    answer_mode.drop(bind, checkfirst=True)
    graph_status.drop(bind, checkfirst=True)
