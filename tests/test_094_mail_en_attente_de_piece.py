"""Deux noms donnent deux propositions, sans droit de lecture ni d'envoi."""

from unittest.mock import AsyncMock

import pytest
from app.routers import chat
from app.services import workspace_tools
from app.services.tool_confirmations import register_pending

from tests import test_094_pdf_au_mail as pdf
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_pdf_au_mail import CLIENT, accord, url

boite = pdf.boite
MAIL = {"to": CLIENT, "subject": "Pose", "body": "Bonjour Zoé"}


@pytest.mark.parametrize("demande", [
    "Deux messages, chacun avec son propre fichier.",
    "Fais-lui suivre ces documents séparément.",
    "Un premier courriel pour le plan, un deuxième pour le relevé.",
    "Prépare les deux envois pour Zoé.",
])
async def test_deux_noms_deux_cartes_sans_autorisation(client, boite, monkeypatch, demande):
    transport = AsyncMock(side_effect=AssertionError("Un nom n’autorise pas un envoi"))
    monkeypatch.setattr(chat, "execute_workspace_tool", transport)
    noms = ["Plan initial.pdf", "Relevé de mesures.docx"]
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(*[("send_email", MAIL | {"attachments": [nom]}) for nom in noms]), flux_texte("Pièces à vérifier.")])
    fil = cartes["send_email"]["conversation_id"]
    retours = [m["content"] for m in appels[1]["messages"] if m.get("role") == "tool"]
    assert len(retours) == 2 and all("L’envoi est bloqué" in t for t in retours)
    visibles = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert len({c["confirmation_id"] for c in visibles}) == 2
    assert [c["arguments"]["attachments"] for c in visibles] == [[n] for n in noms]
    for carte in visibles:
        assert "_piece_ecran" not in carte["arguments"]
        assert (await client.get(url(fil, carte))).status_code == 404
        verdict = (await accord(client, fil, carte)).json()
        assert verdict["status"] == "refused" and "Aucun mail envoyé" in verdict["result"]
    transport.assert_not_awaited()
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("champs", [
    {"attachments": ["../plan.pdf"]}, {"attachments": [r"C:\client\prix.pdf"]},
    {"attachments": [{"filename": "plan.pdf"}]}, {"attachments": []},
    {"attachments": ["a.pdf"], "piece_facturation": "DEV-0000"},
    {"attachments": ["a.pdf"], "joindre_pdf": "devis"},
    {"attachments": ["a.pdf"], "body": "Voici le devis en pièce jointe."},
    {"attachments": ["a.pdf"], "_piece_ecran": {"nom": "a.pdf"}},
    {"attachments": ["a.pdf"], "piece_jointe": "b.pdf"},
])
async def test_aucune_carte_pour_un_chemin_ou_un_pdf_impose(client, boite, monkeypatch, champs):
    _, cartes, _ = await _jouer(client, monkeypatch, "Prépare le mail", [
        outils(("send_email", MAIL | champs)), flux_texte("Quelle pièce ?")])
    assert not cartes
    boite.send_message.assert_not_called()


async def test_la_garde_reste_au_transport_et_sur_une_ancienne_carte(client, boite, db_session):
    fil = (await client.post("/api/chat/conversations", json={"title": "Pièce"})).json()["id"]
    mail = MAIL | {"attachments": ["a.pdf"], "_provenance_documents": "sans_document"}
    resultat = await workspace_tools._send_email(mail, db_session, fil)
    assert "Aucun mail envoyé" in resultat
    carte = {"confirmation_id": register_pending("send_email", mail, fil)}
    assert (await accord(client, fil, carte)).json()["status"] == "refused"
    boite.send_message.assert_not_called()
