"""0.93, Plateau (passe 5) : « Prépare la relance de l'imprimerie » partait comme si le client n'avait rien dit,
alors qu'il demandait la veille de payer en deux fois ; et « Dis à la syndic que c'est ok pour mardi » ouvrait une
conversation neuve à côté de sa question. Boîte et adresses inventées."""
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from app.services import workspace_tools as wt
from app.services.email.base_provider import EmailMessageDTO

MOI, ROCHE = "moi@exemple.test", "o.roche@imprimerie.test"
DEUX_FOIS = "Notre trésorerie est tendue. Pouvons-nous régler en deux fois, fin janvier et fin février ?"


def _dto(identifiant, objet, de, a, heures, corps=None, parent=None):
    return EmailMessageDTO(id=identifiant, subject=objet, from_email=de, from_name="Olivier Roche" if de == ROCHE else "Moi", to_emails=[a],
                           message_id=f"<{identifiant}@exemple.test>", in_reply_to=parent, body_plain=corps,
                           date=datetime.now(UTC) - timedelta(hours=heures))


RECU = _dto("roche", "Votre facture de novembre", ROCHE, MOI, 30, DEUX_FOIS)
RELANCE = {"to": ROCHE, "subject": "Relance, facture FACT-2026-027", "body": "Bonjour, la facture reste impayée."}


def _boite(recus, envoyes=()):
    fournisseur = MagicMock()
    fournisseur.lire_en_tetes_suivi = AsyncMock(return_value=(list(recus), list(envoyes), False))
    return fournisseur


async def _attend(monkeypatch, recus, envoyes=(), arguments=RELANCE):
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(_boite(recus, envoyes), None)))
    return await wt.message_laisse_sans_reponse(arguments, await wt.lire_le_courrier(arguments, None))


async def test_le_message_sans_reponse_revient_au_modele(monkeypatch):
    attend = await _attend(monkeypatch, [_dto("vieux", "Bonjour", ROCHE, MOI, 400, "ancien"), RECU])
    assert attend is not None and attend.nom == "Olivier Roche" and attend.objet == "Votre facture de novembre"
    dit = attend.pour_le_modele()
    assert dit.startswith(wt.MAIL_A_REVOIR) and DEUX_FOIS in dit and "« Re: Votre facture de novembre »" in dit
    assert "Votre facture de novembre" in attend.pour_la_carte() and DEUX_FOIS not in attend.pour_la_carte()


@pytest.mark.parametrize("recus,envoyes,arguments", [
    ([RECU], [_dto("e", "Re: Votre facture de novembre", MOI, ROCHE, 2, parent="<roche@exemple.test>")], RELANCE),
    ([_dto("vieux", "Votre facture de mars", ROCHE, MOI, 24 * 40, "Merci")], [], RELANCE),
    ([RECU], [], {**RELANCE, "to": "autre@exemple.test"}),
    ([RECU], [], {**RELANCE, "to": f"{ROCHE}, autre@exemple.test"}),
    ([], [], RELANCE),
], ids=["deja-repondu", "trop-ancien", "autre-personne", "plusieurs", "rien-recu"])
async def test_sinon_la_carte_se_pose_sans_rien_dire(monkeypatch, recus, envoyes, arguments):
    assert await _attend(monkeypatch, recus, envoyes, arguments) is None
    if "," in arguments["to"]:
        assert await _attend(monkeypatch, recus, envoyes, {**arguments, "to": arguments["to"].split(", ")}) is None


async def test_un_mail_sur_un_autre_sujet_ne_repond_pas_a_la_question(monkeypatch):
    """« Écris à la mairie pour avoir le cahier des charges » : THÉRÈSE lui avait écrit entre-temps pour une visite,
    et ne savait plus de quel marché il s'agissait. Le message repart au modèle, la carte n'en dit rien."""
    attend = await _attend(monkeypatch, [RECU], [_dto("e", "Report de la visite", MOI, ROCHE, 2)])
    assert attend is not None and attend.ecrit_depuis == "Report de la visite"
    assert "sur un autre sujet : « Report de la visite »" in attend.pour_le_modele() and "sans réponse depuis" not in attend.pour_le_modele()


async def test_une_boite_muette_ne_bloque_pas_la_carte(monkeypatch):
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(None, "Aucun compte")))
    assert await wt.lire_le_courrier(RELANCE, None) is None
    assert await wt.message_laisse_sans_reponse(RELANCE, None) is None


REPONSE = {"to": ROCHE, "subject": "Re: Votre facture de novembre", "body": "Bonjour, votre demande de règlement en deux fois est bien notée."}
RELANCE_DU_MEME_NOM = {**RELANCE, "subject": "Votre facture de novembre, relance"}
AUTRE = {"to": "autre@exemple.test", "subject": "Rappel", "body": "Bonjour, votre facture arrive à échéance."}


@pytest.mark.parametrize("tours,cartes_attendues,avis", [
    ([[RELANCE], [REPONSE]], [REPONSE["subject"]], [False]),
    ([[RELANCE], [RELANCE]], [RELANCE["subject"]], [True]),
    # Vu avec Mistral Large : l'objet du client était repris tout seul, et sa question ignorée.
    ([[RELANCE_DU_MEME_NOM], [REPONSE]], [REPONSE["subject"]], [False]),
    # Plusieurs mails d'un coup : chacun garde sa carte, celle du client qui attend le dit.
    ([[RELANCE, AUTRE]], [RELANCE["subject"], AUTRE["subject"]], [True, False]),
], ids=["il-en-tient-compte", "il-insiste", "meme-objet-sans-lire", "deux-mails"])
async def test_dans_la_conversation(client, monkeypatch, tours, cartes_attendues, avis):
    from app.models.database import get_session_context
    from app.models.entities import EmailAccount
    from app.services.providers.base import LLMProvider

    from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
    from tests.test_chat_contact_puis_tache import flux_outils

    async with get_session_context() as session:
        session.add(EmailAccount(id="atelier", email=MOI, provider="imap", imap_host="i.test", imap_password="fictif", smtp_host="s.test"))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(_boite([RECU]), None)))
    appels, cartes, _ = await _jouer(client, monkeypatch, "Relance l'imprimerie Roche", [
        *(flux_outils(LLMProvider.SYNTHETIC, [("send_email", a) for a in mails]) for mails in tours), flux_texte("À valider.")])
    fil = cartes["send_email"]["conversation_id"]
    attente = [c["arguments"] for c in (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]]
    assert sorted(c["subject"] for c in attente) == sorted(cartes_attendues)
    assert ["a_savoir" in next(c for c in attente if c["subject"] == objet) for objet in cartes_attendues] == avis
    if len(tours) > 1:
        assert "deux fois" in json.dumps(appels[1], ensure_ascii=False, default=str), "le modèle a lu ce que le client demandait"


async def test_un_message_deja_lu_ne_coute_pas_un_tour_de_plus(client, monkeypatch):
    from app.models.database import get_session_context
    from app.models.entities import EmailAccount
    from app.services.providers.base import LLMProvider

    from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
    from tests.test_chat_contact_puis_tache import flux_outils

    async with get_session_context() as session:
        session.add(EmailAccount(id="atelier", email=MOI, provider="imap", imap_host="i.test", imap_password="fictif", smtp_host="s.test"))
    fournisseur = _boite([RECU])
    fournisseur.list_messages = AsyncMock(return_value=([RECU], None))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    appels, cartes, _ = await _jouer(client, monkeypatch, "Réponds à l'imprimerie que c'est d'accord", [
        flux_outils(LLMProvider.SYNTHETIC, [("read_emails", {"query": ROCHE, "max_results": 1})]),
        flux_outils(LLMProvider.SYNTHETIC, [("send_email", REPONSE)]), flux_texte("À valider.")])
    assert set(cartes) == {"send_email"} and len(appels) == 3
