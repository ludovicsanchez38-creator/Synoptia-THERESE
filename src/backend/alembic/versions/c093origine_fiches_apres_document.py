"""Garder l'origine d'une fiche écrite après la lecture d'un document."""

import sqlalchemy as sa
from alembic import op

revision = "c093origine"
down_revision = "c093quotidien"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("origines_documentaires"):
        op.create_table(
            "origines_documentaires",
            sa.Column("entity_type", sa.String(), primary_key=True),
            sa.Column("entity_id", sa.String(), primary_key=True),
            sa.Column("documents", sa.String(), nullable=False),
            sa.Column("conversation_id", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )


def downgrade() -> None:
    op.drop_table("origines_documentaires")
