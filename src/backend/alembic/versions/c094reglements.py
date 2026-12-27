"""Versements datés en centimes. Une facture ancienne conserve son paiement unique."""

import sqlalchemy as sa
from alembic import op

revision = "c094reglements"
down_revision = "c094envoipdf"
branch_labels = None
depends_on = None


def upgrade() -> None:
    colonnes = sa.inspect(op.get_bind()).get_columns("invoices")
    if "versements" not in {colonne["name"] for colonne in colonnes}:
        op.add_column("invoices", sa.Column("versements", sa.Text(), nullable=True))


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM invoices WHERE versements IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("Retour impossible sans perdre les paiements fractionnés.")
    with op.batch_alter_table("invoices") as table:
        table.drop_column("versements")
