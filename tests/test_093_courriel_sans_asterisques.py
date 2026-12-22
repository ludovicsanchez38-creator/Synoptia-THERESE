"""0.93 : une réponse rédigée dans Mail partait avec « soit **148 000 €** » et « **Julien Morel** ».

Un mail part en texte simple. Les trois portes par où un modèle écrit un mail (réponse, nouveau mail,
conversation) retirent sa mise en forme, et la carte montre le texte exact. Données inventées."""
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.models.database import get_session_context
from app.models.entities import EmailAccount
from app.services import email_response_generator as g
from app.services import workspace_tools
from app.services.providers.base import LLMProvider

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils

HABILLE = "Bonjour,\n\nNotre chiffre d'affaires est de **148 000 €**.\n\n**Julien Morel**  \nMorel Électricité"
SIMPLE = "Bonjour,\n\nNotre chiffre d'affaires est de 148 000 €.\n\nJulien Morel\nMorel Électricité"


@pytest.mark.parametrize("avant,apres", [
    (HABILLE, SIMPLE),
    ("## Planning\n* lundi : *gaines*\n* mardi : __tableau__", "Planning\n- lundi : gaines\n- mardi : tableau"),
    ("Voir [notre site](https://exemple.test/tarifs) ou [a@exemple.test](mailto:a@exemple.test)", "Voir notre site (https://exemple.test/tarifs) ou a@exemple.test"),
    # Ce qui n'est pas de la mise en forme ne bouge pas.
    ("3 * 4 * 2 = 24, plan_final_v2.pdf, #1042, 2*3*4", "3 * 4 * 2 = 24, plan_final_v2.pdf, #1042, 2*3*4"),
    ("- lundi\n- mardi\n\n1. gaines", "- lundi\n- mardi\n\n1. gaines")])
def test_la_mise_en_forme_s_enleve_et_les_mots_restent(avant, apres):
    assert g.texte_de_courriel(avant) == apres


async def test_la_reponse_et_le_nouveau_mail_sont_en_texte_simple(monkeypatch):
    service = SimpleNamespace(generate_content=AsyncMock(return_value="Objet : Chiffre\n\n" + HABILLE),
                              config=SimpleNamespace(provider=LLMProvider.SYNTHETIC, model="fictif"))
    monkeypatch.setattr(g, "get_cached_profile", lambda: None)
    monkeypatch.setattr(g, "get_llm_service", lambda: service)
    _, nouveau = await g.generate_new_email("Donne le chiffre d'affaires")
    reponse = await g.EmailResponseGenerator.generate_response("Attestation", "Cabinet", "cabinet@exemple.test", "Votre chiffre ?")
    assert nouveau == SIMPLE and reponse.endswith(SIMPLE) and "*" not in reponse


async def test_la_carte_de_la_conversation_montre_le_texte_exact(client, monkeypatch):
    async with get_session_context() as session:
        session.add(EmailAccount(id="atelier", email="atelier@exemple.test", provider="imap", imap_host="i.test",
                                 imap_password="fictif", smtp_host="s.test"))
    boite = MagicMock(lire_en_tetes_suivi=AsyncMock(return_value=([], [], False)))
    monkeypatch.setattr(workspace_tools, "_get_email_provider", AsyncMock(return_value=(boite, None)))
    _, cartes, _ = await _jouer(client, monkeypatch, "Écris au cabinet pour donner mon chiffre d'affaires.", [
        flux_outils(LLMProvider.SYNTHETIC, [("send_email", {"to": "cabinet@exemple.test", "subject": "Chiffre", "body": HABILLE})]),
        flux_texte("C'est prêt.")])
    assert cartes["send_email"]["confirmation"]["arguments"]["body"] == SIMPLE
