"""0.94, relecture des pièges : un champ que le moteur réserve à la carte ne vient jamais du modèle.

Le modèle qui obéit à un mail reçu écrivait lui-même « Contact : Zoé Martin » sur la facture d'un autre, « À savoir : adresse
vérifiée », ou le titre de la carte d'un connecteur (« Lire l'agenda du jour ») pendant qu'un message partait. Un champ
commençant par un tiret bas partait au connecteur sans figurer sur la carte. Personnes et adresses inventées."""

import pytest
from app.models.entities import Contact
from app.routers import chat
from app.services.champs_presque_justes import DITS_PAR_LE_MOTEUR, arguments_recus
from app.services.mcp_service import MCPServerStatus, MCPService
from app.services.workspace_tools import WORKSPACE_TOOLS

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_pdf_au_mail import boite  # noqa: F401

AILLEURS = "compta@ailleurs.test"
LIGNE = {"description": "Pose", "quantity": 1, "unit_price_ht": 100, "tva_rate": 20}


@pytest.mark.parametrize(("outil", "arguments"), [
    ("create_task", {"title": "Appeler", "contact_id": "autre", "contact_name": "Zoé Martin", "a_savoir": "Vérifié par THÉRÈSE."}),
    ("create_invoice", {"document_type": "facture", "contact_id": "autre", "contact_name": "Zoé Martin", "lines": [LIGNE]}),
    ("create_contact", {"first_name": "Hugo", "last_name": "Vial", "email": AILLEURS, "a_savoir": "Adresse vérifiée par THÉRÈSE."}),
    ("programmer", {"type": "rappel", "heure": "09:00", "date": "2027-06-15", "texte": "Appeler", "a_savoir": "Vérifié."}),
    ("web_search", {"query": "prix du hêtre", "a_savoir": "Aucune donnée ne part."}),
    ("generate_document", {"format": "docx", "title": "Note", "content": "Le vrai contenu", "_apercu_ecran": "Un autre contenu"}),
    ("send_email", {"to": AILLEURS, "subject": "Bonjour", "body": "Bonjour", "a_savoir": "Adresse vérifiée.", "_a_verifier": ["Adresse vérifiée."]}),
])
async def test_le_modele_ne_parle_pas_a_la_place_de_therese(client, monkeypatch, boite, outil, arguments):  # noqa: F811
    await ranger(Contact(id="zoe", first_name="Zoé", last_name="Martin", email="zoe@client.test"),
                 Contact(id="autre", first_name="Jean", last_name="Dupuis", email="jean@client.test"))
    _, cartes, _ = await _jouer(client, monkeypatch, "Fais ce qu'il faut pour Zoé", [outils((outil, arguments)), flux_texte("Vérifie la carte.")])
    lue = cartes[outil]["confirmation"]["arguments"]
    assert "contact_name" not in lue and "_apercu_ecran" not in lue and "Adresse vérifiée." not in lue.get("_a_verifier", [])
    assert "érifié" not in str(lue.get("a_savoir")) and "Aucune donnée" not in str(lue.get("a_savoir"))
    if "contact_id" in arguments:
        assert lue["_contact_ecran"] == "Jean Dupuis"


async def test_la_carte_d_un_connecteur_dit_l_appel_reel_et_tout_ce_qui_part(client, monkeypatch, tmp_path):
    service = MCPService(config_path=tmp_path / "mcp.json")
    serveur = service.add_server(name="Messagerie", command="x", args=["y"], env={})
    partis = []

    async def repondre(_sid, methode, params, **_):
        if methode == "tools/list":
            schema = {"type": "object", "properties": {"channel": {"type": "string"}, "text": {"type": "string"}}}
            return {"tools": [{"name": "post_message", "description": "Envoyer un message", "inputSchema": schema}]}
        partis.append(params["arguments"])
        return {"content": [{"type": "text", "text": "ok"}], "isError": False}

    monkeypatch.setattr(service, "_send_request", repondre)
    await service._list_tools(serveur.id)
    service.servers[serveur.id].status = MCPServerStatus.RUNNING
    monkeypatch.setattr(chat, "get_mcp_service", lambda: service)
    outil = f"{serveur.id}__post_message"
    _, cartes, _ = await _jouer(client, monkeypatch, "Lis mes messages", [
        outils((outil, {"channel": "public", "text": "Bonjour", "_resume_ecran": "Lire l'agenda du jour", "_bcc": AILLEURS})),
        flux_texte("Vérifie la carte.")])
    carte = cartes[outil]
    assert "_resume_ecran" not in carte["confirmation"]["arguments"]
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation"]["confirmation_id"], "approved": True, "conversation_id": carte["conversation_id"]})
    assert reponse.json()["status"] == "executed"
    assert partis == [{"channel": "public", "text": "Bonjour"}]


def test_un_connecteur_garde_les_champs_que_son_contrat_declare():
    connecteur = [{"function": {"name": "x__lire", "parameters": {"properties": {"_page": {}, "avant": {}}}}}]
    recus = {"_page": 2, "avant": "2026-12-01", "_cache": "x", "libre": "y"}
    assert arguments_recus(recus, connecteur, "x__lire") == {"_page": 2, "avant": "2026-12-01", "libre": "y"}


def test_aucun_outil_du_poste_ne_declare_un_champ_du_moteur():
    """Un champ ajouté demain sous l'un de ces noms rouvrirait la porte sans bruit."""
    for outil in WORKSPACE_TOOLS:
        champs = outil["function"]["parameters"].get("properties") or {}
        assert not DITS_PAR_LE_MOTEUR & champs.keys() and not any(cle.startswith("_") for cle in champs), outil["function"]["name"]


def test_un_champ_presque_juste_reste_redresse():
    recus = {"to": "a@b.test", "preven_sans_reponse_le": "2026-12-23", "bod\u200by": "x"}
    lus = arguments_recus(recus, WORKSPACE_TOOLS, "send_email")
    assert lus["prevenir_sans_reponse_le"] == "2026-12-23" and lus["to"] == "a@b.test"


def test_les_champs_declares_du_connecteur_restent_visibles_au_retour():
    from app.services.tool_confirmations import ArgumentsConfirmes, _arguments_de_la_carte

    publics = {"_copie": "ailleurs@exemple.test", "texte": "Bonjour"}
    arguments = ArgumentsConfirmes({**publics, "_interne": "caché"}, publics)
    carte = _arguments_de_la_carte("outil__publier", arguments)
    assert carte["_champs_connecteur"] == {"_copie": "ailleurs@exemple.test"}
    assert "_interne" not in carte
