"""0.93 (Plateau, passe 1) : `preven_sans_reponse_le`, l'alerte annoncée et jamais posée."""

from datetime import date, timedelta

import pytest
from app.models.database import get_session_context
from app.models.entities import EmailAccount
from app.services.champs_presque_justes import champs_d_un_outil, redresser_les_champs
from app.services.providers.base import LLMProvider
from app.services.workspace_tools import SEND_EMAIL_TOOL

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils

CHAMPS = champs_d_un_outil([SEND_EMAIL_TOOL], "send_email")
#: Une date passée n'a plus de carte : le clic ne poserait aucune surveillance.
BIENTOT = (date.today() + timedelta(days=3)).isoformat()


def test_le_champ_mal_ecrit_rejoint_le_bon():
    assert redresser_les_champs({"to": "a@b.test", "preven_sans_reponse_le": "2026-12-23"}, CHAMPS) == {
        "to": "a@b.test", "prevenir_sans_reponse_le": "2026-12-23"}


@pytest.mark.parametrize("arguments", [
    {"to": "a@b.test", "content": "Bonjour"}, {"_provenance": "x"},
    {"prevenir_sans_reponse_le": "2026-12-23", "preven_sans_reponse_le": "2026-12-30"},
])
def test_rien_d_autre_ne_bouge(arguments):
    assert redresser_les_champs(arguments, CHAMPS) == arguments


def test_un_connecteur_garde_ses_noms():
    assert champs_d_un_outil([{"function": {"name": "odoo__search", "parameters": {"properties": {"model": {}}}}}], "odoo__search") == []


async def test_l_alerte_demandee_est_sur_la_carte(client, monkeypatch):
    async with get_session_context() as session:
        session.add(EmailAccount(id="b", email="moi@exemple.test", provider="imap", imap_host="i.test",
                                 imap_password="factice", smtp_host="s.test"))
    appels, cartes, texte = await _jouer(client, monkeypatch, "Envoie un mail à luc@clients.test et préviens-moi s'il ne répond pas d'ici mercredi.", [
        flux_outils(LLMProvider.SYNTHETIC, [("send_email", {
            "to": "luc@clients.test", "subject": "Devis", "body": "Bonjour", "preven_sans_reponse_le": BIENTOT})]),
        flux_texte("Le mail est prêt."),
    ])
    assert "send_email" in cartes, (texte, [o["function"]["name"] for o in appels[0]["tools"]])
    assert cartes["send_email"]["confirmation"]["arguments"]["prevenir_sans_reponse_le"] == BIENTOT
