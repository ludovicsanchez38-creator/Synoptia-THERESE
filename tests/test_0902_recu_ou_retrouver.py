"""0.90.2 (rejeu du 08/12, Mistral, geste 5) : « retrouve-le » juste après un
document créé recevait parfois, sans recherche, « le fichier se trouve dans tes
téléchargements ». Le reçu rejoué au modèle dit où le fichier se retrouve."""

from __future__ import annotations

from app.models.entities import Message
from app.routers import chat
from app.services.recu_du_document import extra_du_recu

FICHIER = {"name": "Notes de frais novembre.xlsx", "path": "/tmp/x.xlsx", "format": "xlsx"}


def _recu(extra: str | None, contenu: str = "Document XLSX créé : Notes de frais novembre.xlsx") -> Message:
    return Message(conversation_id="c", role="assistant", content=contenu,
                   model=chat.MODELE_RECU_CONFIRME, extra_data=extra)


def test_le_recu_d_un_document_dit_ou_le_retrouver():
    for relire in (True, False):
        relu = chat._contenu_rejoue(
            _recu(extra_du_recu([FICHIER], {"content": "| a |\n|---|\n| 1 |"})), relire_contenu=relire)
        assert "« Fichier généré »" in relu and "« Télécharger »" in relu
        assert "pas dans Téléchargements tant qu'il ne l'y a pas enregistré" in relu


def test_un_recu_sans_fichier_ne_parle_pas_d_emplacement():
    relu = chat._contenu_rejoue(_recu(None, "Contact créé : Camille Roux"))
    assert "Fichier généré" not in relu and "Téléchargements" not in relu
