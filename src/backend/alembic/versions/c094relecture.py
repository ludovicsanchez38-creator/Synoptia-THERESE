"""Portée de relecture des fiches mémoire, indéterminée pour les fiches existantes."""

import sqlalchemy as sa
from alembic import op

revision = "c094relecture"
down_revision = "c094numero"
branch_labels = None
depends_on = None


def upgrade() -> None:
    colonnes = sa.inspect(op.get_bind()).get_columns("memory_cards")
    if "relecture" not in {colonne["name"] for colonne in colonnes}:
        op.add_column("memory_cards", sa.Column("relecture", sa.Text(), nullable=True))


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM memory_cards WHERE relecture IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("Retour impossible sans perdre la portée de relecture des fiches.")
    with op.batch_alter_table("memory_cards") as table:
        table.drop_column("relecture")
