"""Mémorise l'organisation Microsoft facultative, sans réécrire les comptes."""

import sqlalchemy as sa
from alembic import op

revision = "jmicrosoft01organisation"
down_revision = "c090epingle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspection = sa.inspect(op.get_bind())
    if "email_accounts" not in inspection.get_table_names():
        return
    if "microsoft_tenant_id" not in {colonne["name"] for colonne in inspection.get_columns("email_accounts")}:
        op.add_column("email_accounts", sa.Column("microsoft_tenant_id", sa.String(36), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("email_accounts") as batch:
        batch.drop_column("microsoft_tenant_id")
