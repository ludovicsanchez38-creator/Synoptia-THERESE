"""L’accord d’envoi doit porter aussi sur la visibilité des destinataires du mail."""

from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.services.tool_confirmations import arguments_en_attente, register_pending

from tests import test_094_mail_a_tous as mails

boite = mails.boite
DESTINATAIRES = [f"client{i}@exemple.test" for i in range(10)]


@pytest.mark.parametrize("public", [
    {"to": ", ".join(DESTINATAIRES)},
    {"to": DESTINATAIRES},
    {"to": "; ".join(DESTINATAIRES[:2])},
    {"to": DESTINATAIRES[0], "cc": DESTINATAIRES[1]},
    {"to": DESTINATAIRES[:1], "cc": ", ".join(DESTINATAIRES[1:])},
])
async def test_la_carte_reste_en_attente_avant_le_choix_explicite(client, monkeypatch, public):
    envoi = AsyncMock(return_value="Mail envoyé")
    monkeypatch.setattr(chat, "execute_workspace_tool", envoi)
    arguments = {**public, "subject": "Ouverture", "body": "Demain à 9 h."}
    identifiant = register_pending("send_email", arguments)
    accord = {"confirmation_id": identifiant, "approved": True}
    sans_choix = await client.post("/api/chat/confirm-tool", json=accord)
    assert sans_choix.status_code == 422 and "adresses" in sans_choix.json()["message"]
    assert arguments_en_attente(identifiant, fil=None) is not None
    envoi.assert_not_awaited()
    accord["accord_adresses_visibles"] = True
    reponse = await client.post("/api/chat/confirm-tool", json=accord)
    assert reponse.status_code == 200 and reponse.json()["status"] == "executed"
    envoi.assert_awaited_once()
    for cle, valeur in public.items():
        assert envoi.await_args.args[1][cle] == valeur
    assert "accord_adresses_visibles" not in envoi.await_args.args[1]
    assert (await client.post("/api/chat/confirm-tool", json=accord)).status_code == 404
    envoi.assert_awaited_once()


async def test_le_modele_ne_peut_pas_cocher_et_l_annulation_reste_possible(client, monkeypatch):
    envoi = AsyncMock()
    monkeypatch.setattr(chat, "execute_workspace_tool", envoi)
    identifiant = register_pending("send_email", {"to": DESTINATAIRES, "accord_adresses_visibles": True})
    decision = {"confirmation_id": identifiant, "approved": True}
    assert (await client.post("/api/chat/confirm-tool", json=decision)).status_code == 422
    decision["approved"] = False
    assert (await client.post("/api/chat/confirm-tool", json=decision)).json()["status"] == "cancelled"
    envoi.assert_not_awaited()


@pytest.mark.parametrize("demande", [
    "fermeture annuelle (dates à l'agenda) : un mot à chacun de mes clients",
    "Un petit courriel aux habitués pour leur dire qu’on ferme en août.",
    "Fais circuler l’avis de congés auprès des dix familles.",
    "Ces personnes doivent recevoir l’annonce par mail aujourd’hui.",
])
async def test_la_visibilite_est_decidee_sur_la_carte_et_reverifiee_au_retour(client, monkeypatch, boite, demande):
    # Le groupe recopié ne représente pas tout le carnet. Même une sélection doit rester privée par défaut.
    await mails.ranger(*(mails.fiche(f"Client {n}", adresse)
                         for n, adresse in enumerate([*DESTINATAIRES, "autre@exemple.test"])))
    lettre = {"to": ", ".join(DESTINATAIRES), "subject": "Congés", "body": "Bonjour, l’atelier ferme en août."}
    _, fil, carte = await mails.proposer(client, monkeypatch, demande, lettre)
    assert carte["arguments"]["to"] == lettre["to"]
    choix = {"confirmation_id": carte["confirmation_id"], "conversation_id": fil, "approved": True}
    assert (await client.post("/api/chat/confirm-tool", json=choix)).status_code == 422
    boite.send_message.assert_not_awaited()
    retour = await client.get(f"/api/chat/conversations/{fil}/confirmations")
    assert retour.json()["confirmations"] == [carte]
    choix["accord_adresses_visibles"] = True
    assert (await client.post("/api/chat/confirm-tool", json=choix)).json()["status"] == "executed"
    boite.send_message.assert_awaited_once()
    assert boite.send_message.await_args.args[0].to == DESTINATAIRES
