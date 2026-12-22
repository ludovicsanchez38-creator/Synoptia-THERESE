"""0.93 (Plateau, passe 1) : « Réponds à Mme Rolland que c'est d'accord ».

La réponse partait hors du fil, un refus du serveur s'affichait « le détail est
au journal », et le message suivant recevait un avis sur « des extraits de tes
documents » alors qu'aucun document n'avait servi. Boîte et adresses inventées.
"""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import aiosmtplib
import pytest
from app.models.database import get_session_context
from app.models.entities import Conversation, Message
from app.routers.chat import _contenu_rejoue
from app.services import workspace_tools
from app.services.email.base_provider import EmailMessageDTO
from app.services.tool_confirmations import register_pending
from sqlmodel import select

CLIENTE = "c.rolland@clients.test"


def _recu(identifiant, objet, *, de=CLIENTE, heures=1, rfc=None, references=None):
    dto = EmailMessageDTO(id=identifiant, subject=objet, from_email=de, to_emails=["moi@exemple.test"],
                          date=datetime.now(UTC) - timedelta(hours=heures), message_id=rfc or f"<{identifiant}@clients.test>")
    dto.references = references
    return dto


@pytest.fixture
def boite(monkeypatch):
    fournisseur = MagicMock()
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=([], [], False))
    fournisseur.send_message = AsyncMock(return_value="Sent::9")
    monkeypatch.setattr(workspace_tools, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    monkeypatch.setattr(workspace_tools, "ATTENTES_DE_LA_COPIE_S", ())
    return fournisseur


async def _envoyer(client, objet="Re : Chauffe-eau : quand venir ?", origine="sans_document"):
    async with get_session_context() as session:
        session.add(Conversation(id="fil", title="Réponse"))
    carte = register_pending("send_email", {
        "to": CLIENTE, "subject": objet, "body": "C'est d'accord.", "_provenance_documents": origine}, "fil")
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte, "approved": True, "conversation_id": "fil"})
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


async def test_la_reponse_part_dans_le_fil_du_dernier_message(client, boite):
    boite.lire_en_tetes_suivi.return_value = ([
        _recu("vieux", "Chauffe-eau : quand venir ?", heures=40),
        _recu("bon", "RE: Chauffe-eau : quand venir ?", heures=2, references="<vieux@clients.test> <moi@exemple.test>"),
        _recu("autre-objet", "Fuite", heures=1),
        _recu("autre-personne", "Chauffe-eau : quand venir ?", de="x@clients.test"),
    ], [], False)
    await _envoyer(client)
    demande = boite.send_message.await_args.args[0]
    assert demande.in_reply_to == "<bon@clients.test>" and demande.reply_to_message_id == "bon"
    assert demande.references.split() == ["<vieux@clients.test>", "<moi@exemple.test>", "<bon@clients.test>"]


@pytest.mark.parametrize("objet", ["Votre devis", "Re : Un objet jamais reçu"])
async def test_un_envoi_neuf_ne_se_rattache_a_rien(client, boite, objet):
    boite.lire_en_tetes_suivi.return_value = ([_recu("bon", "Chauffe-eau : quand venir ?")], [], False)
    await _envoyer(client, objet)
    assert boite.send_message.await_args.args[0].in_reply_to is None


async def test_une_boite_illisible_n_empeche_pas_l_envoi_accepte(client, boite):
    boite.lire_en_tetes_suivi.side_effect = OSError("coupure")
    assert "E-mail envoyé" in (await _envoyer(client))["result"]
    boite.send_message.assert_awaited_once()


@pytest.mark.parametrize(("cause", "attendu"), [
    (aiosmtplib.SMTPDataError(554, "5.7.1 message refusé"), "554 5.7.1 message refusé"),
    (aiosmtplib.SMTPDataError(451, "4.7.1 Try again later"), "réessayer plus tard"),
    (aiosmtplib.SMTPRecipientsRefused([aiosmtplib.SMTPRecipientRefused(550, "inconnue", CLIENTE)]), "refuse l'adresse " + CLIENTE),
])
async def test_un_refus_du_serveur_se_dit(client, boite, cause, attendu):
    panne = RuntimeError("SMTP : refus")
    panne.__cause__ = cause
    boite.send_message.side_effect = panne
    resultat = (await _envoyer(client))["result"]
    assert attendu in resultat and "Rien n'a été envoyé" in resultat and "journal" not in resultat


async def test_un_serveur_injoignable_n_a_rien_envoye(client, boite):
    panne = RuntimeError("SMTP : connexion refusée par le serveur (port 465).")
    panne.__cause__ = aiosmtplib.SMTPConnectError("Error connecting")
    boite.send_message.side_effect = panne
    resultat = (await _envoyer(client))["result"]
    assert "ne répond pas" in resultat and "Rien n'a été envoyé" in resultat and "peut-être" not in resultat


async def test_sans_reponse_claire_le_doute_se_dit(client, boite):
    boite.send_message.side_effect = RuntimeError("coupure après l'envoi")
    resultat = (await _envoyer(client))["result"]
    assert "peut-être parti" in resultat and "Rien n'a été envoyé" not in resultat


async def _messages():
    async with get_session_context() as session:
        return (await session.execute(select(Message).where(Message.conversation_id == "fil"))).scalars().all()


async def test_le_recu_d_un_mail_reste_sans_document(client, boite):
    recu = await _envoyer(client)
    message, = await _messages()
    assert message.id == recu["message_id"] and message.content == recu["result"]
    assert json.loads(message.extra_data)["provenance_documents"] == "sans_document"


async def test_un_envoi_refuse_se_relit_comme_un_echec(client, boite):
    boite.send_message.side_effect = aiosmtplib.SMTPDataError(554, "non")
    await _envoyer(client)
    message, = await _messages()
    assert "a été tentée et a échoué" in _contenu_rejoue(message)


async def test_un_mail_tire_d_un_document_garde_sa_reserve(client, boite):
    assert "message_id" not in await _envoyer(client, origine="documents")
    assert not await _messages()
