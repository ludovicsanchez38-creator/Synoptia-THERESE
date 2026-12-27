"""Lier l'acompte au devis et conserver les références déduites sur le solde."""

import sqlalchemy as sa
from alembic import op

revision = "c094solde"
down_revision = "c094iban"
branch_labels = None
depends_on = None

_COLONNES = ("acompte_sur_id", "solde_devis")


def upgrade() -> None:
    presentes = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("invoices")}
    for nom in _COLONNES:
        if nom not in presentes:
            op.add_column("invoices", sa.Column(nom, sa.Text(), nullable=True))


def downgrade() -> None:
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM invoices WHERE acompte_sur_id IS NOT NULL OR solde_devis IS NOT NULL LIMIT 1"
    )).first():
        raise RuntimeError("Retour impossible sans perdre les liens entre devis, acomptes et soldes.")
    with op.batch_alter_table("invoices") as table:
        for nom in _COLONNES:
            table.drop_column(nom)
