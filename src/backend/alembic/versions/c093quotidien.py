"""Suivre la réponse à un mail envoyé et programmer un point ou un rappel (0.93)."""

import sqlalchemy as sa
from alembic import op

revision = "c093quotidien"
down_revision = "c092fil"
branch_labels = None
depends_on = None

# Mêmes définitions que models/database.py ; recopiées, car une migration publiée ne bouge plus.
_COLONNES = {
    "attend_reponse": "BOOLEAN NOT NULL DEFAULT 0",
    "message_rfc": "VARCHAR",
    "issue": "VARCHAR",
    "issue_detail": "VARCHAR",
    "verifie_le": "VARCHAR",
}


def upgrade() -> None:
    inspection = sa.inspect(op.get_bind())
    if inspection.has_table("email_follow_ups"):
        presentes = {colonne["name"] for colonne in inspection.get_columns("email_follow_ups")}
        for nom, definition in _COLONNES.items():
            if nom not in presentes:
                op.execute(f"ALTER TABLE email_follow_ups ADD COLUMN {nom} {definition}")
    if inspection.has_table("email_messages") and "in_reply_to" not in {
        colonne["name"] for colonne in inspection.get_columns("email_messages")
    }:
        op.execute("ALTER TABLE email_messages ADD COLUMN in_reply_to VARCHAR")
    if not inspection.has_table("programmations"):
        op.create_table(
            "programmations",
            sa.Column("id", sa.String(), primary_key=True),
            sa.Column("genre", sa.String(), nullable=False),
            sa.Column("texte", sa.String()),
            sa.Column("heure", sa.String(), nullable=False),
            sa.Column("jours", sa.String()),
            sa.Column("le", sa.String()),
            sa.Column("actif", sa.Boolean(), nullable=False, server_default=sa.text("1")),
            sa.Column("conversation_id", sa.String()),
            sa.Column("derniere_echeance", sa.String(), nullable=False),
            sa.Column("dernier_passage", sa.DateTime()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        op.create_index("ix_programmations_genre", "programmations", ["genre"])
        op.create_index("ix_programmations_actif", "programmations", ["actif"])


def downgrade() -> None:
    op.drop_table("programmations")
    with op.batch_alter_table("email_messages") as table:
        table.drop_column("in_reply_to")
    with op.batch_alter_table("email_follow_ups") as table:
        for nom in reversed(_COLONNES):
            table.drop_column(nom)
