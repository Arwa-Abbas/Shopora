"""Persist the recommendation payload with each assistant turn.

Phase 6 turns a search into a ranked recommendation with budget flags and
review evidence. Those are what the dashboard renders, so a refresh must be
able to replay them rather than re-running the agents. Stored as one JSONB
column holding the RecommendationResult (picks with score_components, excluded
items with reasons, weights, sort method) plus the budget assessment and the
per-product review analyses.

Revision ID: 20261110_0006
Revises: 20261109_0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261110_0006"
# NOTE: the revision numbers are not the chain order. 0004 (pgvector) was
# re-parented onto 0005 when the chat tables were decoupled from it, so the
# head before this migration is 0004, not 0005. Chaining onto 0005 would
# fork the history into two heads and make "alembic upgrade head" ambiguous.
down_revision: str | None = "20261109_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "chat_messages",
        sa.Column(
            "recommendations",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("chat_messages", "recommendations")
