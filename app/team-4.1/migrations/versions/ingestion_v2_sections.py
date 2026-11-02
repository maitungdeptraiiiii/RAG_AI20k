"""Add nullable Markdown H1 evidence IDs without rewriting existing chunks.

Uses a descriptive revision to avoid claiming retrieval's reserved 0002 number.
If retrieval 0002 also branches from 0001, integrate with an Alembic merge revision.
"""

import sqlalchemy as sa
from alembic import op

revision = "ingestion_v2_sections"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chunks", sa.Column("section_id", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("chunks", "section_id")
