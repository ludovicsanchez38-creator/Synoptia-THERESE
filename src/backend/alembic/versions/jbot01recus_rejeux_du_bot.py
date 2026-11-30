"""Conserver les reçus des écritures du Bot dans leur transaction."""

import sqlalchemy as sa
from alembic import op

revision = "jbot01recus"
down_revision = "t4memoire03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("bot_receipts"):
        op.create_table(
            "bot_receipts",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("empreinte_charge", sa.String(), nullable=False),
            sa.Column("objet_id", sa.String(), nullable=False),
            sa.Column("cree_le", sa.DateTime(), nullable=False),
        )


def downgrade() -> None:
    op.drop_table("bot_receipts")
