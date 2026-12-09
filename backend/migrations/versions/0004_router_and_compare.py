"""Router decisions, compare mode, and the auto and fused answer modes.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # New enum values can be added inside the migration's transaction (Postgres 12+);
    # they are not used before it commits.
    op.execute("ALTER TYPE answer_mode ADD VALUE IF NOT EXISTS 'auto' BEFORE 'vector'")
    op.execute("ALTER TYPE answer_mode ADD VALUE IF NOT EXISTS 'fused'")
    op.add_column(
        "questions",
        sa.Column(
            "route",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.alter_column("questions", "route", server_default=None)
    op.add_column("questions", sa.Column("comparison_id", sa.UUID(), nullable=True))
    op.create_index("ix_questions_comparison_id", "questions", ["comparison_id"])


def downgrade() -> None:
    op.drop_index("ix_questions_comparison_id", table_name="questions")
    op.drop_column("questions", "comparison_id")
    op.drop_column("questions", "route")
    # Postgres cannot drop enum values: rebuild the type without them.
    op.execute("UPDATE questions SET mode = 'vector' WHERE mode IN ('auto', 'fused')")
    op.execute("ALTER TYPE answer_mode RENAME TO answer_mode_old")
    op.execute("CREATE TYPE answer_mode AS ENUM ('vector', 'graph_local', 'graph_global')")
    op.execute(
        "ALTER TABLE questions ALTER COLUMN mode TYPE answer_mode USING mode::text::answer_mode"
    )
    op.execute("DROP TYPE answer_mode_old")
