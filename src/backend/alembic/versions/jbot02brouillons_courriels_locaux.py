"""Stocker les brouillons locaux indépendamment des comptes de messagerie."""

import sqlalchemy as sa
from alembic import op

revision = "jbot02brouillons"
down_revision = "jbot01recus"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not sa.inspect(op.get_bind()).has_table("email_local_drafts"):
        op.create_table(
            "email_local_drafts",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column(
                "contact_id", sa.String(), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False,
            ),
            sa.Column("destinataires", sa.JSON(), nullable=False),
            sa.Column("objet", sa.String(), nullable=False),
            sa.Column("texte", sa.String(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.Column("revision", sa.Integer(), nullable=False),
        )
        op.create_index("ix_email_local_drafts_contact_id", "email_local_drafts", ["contact_id"])


def downgrade() -> None:
    op.drop_table("email_local_drafts")
