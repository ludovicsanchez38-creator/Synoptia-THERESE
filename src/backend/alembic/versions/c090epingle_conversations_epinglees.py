"""0.90 : épingler une conversation (ajout de Ludo du 05/12/2026).

Une colonne `pinned_at` facultative : la date d'épinglage, `NULL` pour une
conversation qui ne l'est pas. Les conversations existantes restent non
épinglées ; aucune donnée n'est réécrite.
"""

import sqlalchemy as sa
from alembic import op

revision = "c090epingle"
down_revision = "jbot02brouillons"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspection = sa.inspect(op.get_bind())
    if "conversations" not in inspection.get_table_names():
        return
    if "pinned_at" in {c["name"] for c in inspection.get_columns("conversations")}:
        return
    with op.batch_alter_table("conversations") as batch:
        batch.add_column(sa.Column("pinned_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.drop_column("pinned_at")
