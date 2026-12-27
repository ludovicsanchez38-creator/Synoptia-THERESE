"""Une pièce émise en vue d'un envoi peut encore attendre l'accusé du fournisseur."""

import sqlalchemy as sa
from alembic import op

revision = "c094envoipdf"
down_revision = "c093origine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    colonnes = sa.inspect(op.get_bind()).get_columns("invoices")
    if "envoi_non_confirme" not in {colonne["name"] for colonne in colonnes}:
        op.add_column("invoices", sa.Column("envoi_non_confirme", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table("invoices") as table:
        table.drop_column("envoi_non_confirme")
