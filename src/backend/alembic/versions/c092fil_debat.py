"""Conserver le fil du débat sans réécrire les décisions déjà enregistrées."""

import sqlalchemy as sa
from alembic import op

revision = "c092fil"
down_revision = "jmicrosoft01organisation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspection = sa.inspect(op.get_bind())
    if not inspection.has_table("board_decisions"):
        return
    if "fil_debat" not in {colonne["name"] for colonne in inspection.get_columns("board_decisions")}:
        op.add_column("board_decisions", sa.Column("fil_debat", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("board_decisions") as table:
        table.drop_column("fil_debat")
