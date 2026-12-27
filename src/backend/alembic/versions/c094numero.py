"""Conserver le choix unique de reprise de la série des factures et avoirs."""

import sqlalchemy as sa
from alembic import op

revision = "c094numero"
down_revision = "c094solde"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("debut_facturation"):
        op.create_table(
            "debut_facturation",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("annee", sa.Integer(), nullable=False),
            sa.Column("rang", sa.Integer(), nullable=False),
            sa.CheckConstraint("id = 1 AND rang BETWEEN 1 AND 999999999"),
        )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM debut_facturation LIMIT 1")).first():
        raise RuntimeError("Retour impossible sans perdre le choix du premier numéro de facture.")
    op.drop_table("debut_facturation")
