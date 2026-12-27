"""IBAN chiffré à l’émission. Aucune attribution rétroactive aux factures existantes."""

import sqlalchemy as sa
from alembic import op

revision = "c094iban"
down_revision = "c094reglements"
branch_labels = None
depends_on = None


def upgrade() -> None:
    colonnes = sa.inspect(op.get_bind()).get_columns("invoices")
    if "iban_emission" not in {colonne["name"] for colonne in colonnes}:
        op.add_column("invoices", sa.Column("iban_emission", sa.Text(), nullable=True))


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM invoices WHERE iban_emission IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("Retour impossible sans perdre les IBAN des factures émises.")
    with op.batch_alter_table("invoices") as table:
        table.drop_column("iban_emission")
