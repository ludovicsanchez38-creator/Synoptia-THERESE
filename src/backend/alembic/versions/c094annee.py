"""Conserver le choix du premier numéro pour chaque année, y compris le choix initial."""

import sqlalchemy as sa
from alembic import op

revision = "c094annee"
down_revision = "c094relecture"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("series_facturation"):
        op.create_table(
            "series_facturation",
            sa.Column("annee", sa.Integer(), primary_key=True, autoincrement=False),
            sa.Column("rang", sa.Integer(), nullable=False),
            sa.CheckConstraint("rang BETWEEN 1 AND 999999999"),
        )
    op.execute("""
        INSERT INTO series_facturation (annee, rang)
        SELECT annee, rang FROM debut_facturation
        WHERE annee NOT IN (SELECT annee FROM series_facturation)
    """)


def downgrade() -> None:
    if op.get_bind().execute(sa.text("""
        SELECT annee, rang FROM series_facturation EXCEPT SELECT annee, rang FROM debut_facturation
    """)).first():
        raise RuntimeError("Retour impossible sans perdre le choix annuel du premier numéro.")
    op.drop_table("series_facturation")
