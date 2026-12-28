"""Savoir si la personne a choisi l'échéance. Une facture plus ancienne reste sans réponse et garde son comportement."""

import sqlalchemy as sa
from alembic import op

revision = "c094echeance"
down_revision = "c094annee"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "echeance_choisie" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("invoices")}:
        op.add_column("invoices", sa.Column("echeance_choisie", sa.Boolean(), nullable=True))


def downgrade() -> None:
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM invoices WHERE echeance_choisie = 1 AND status = 'draft' LIMIT 1"
    )).first():
        raise RuntimeError("Retour impossible sans perdre les échéances choisies sur des brouillons.")
    with op.batch_alter_table("invoices") as table:
        table.drop_column("echeance_choisie")
