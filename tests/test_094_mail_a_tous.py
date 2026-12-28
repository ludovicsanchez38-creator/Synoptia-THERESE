"""j-courrier-008. Une seule carte, de la demande à la requête du fournisseur. Carnet inventé."""

import base64
import json
from datetime import datetime
from email import message_from_bytes
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_session_context
from app.models.entities import (
    Activity,
    Contact,
    Conversation,
    EmailAccount,
    Invoice,
    OrigineDocumentaire,
)
from app.services import workspace_tools as wt
from app.services.memory_tools import execute_read_contact
from app.services.tool_capabilities import capacites_outils
from app.services.tool_selection import domaines_demandes
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_pdf_au_mail import accord

DEMANDE = "Préviens tous mes clients que la boutique sera fermée lundi."
MAIL = {"to": "tous_mes_clients", "portee_clients": "tous", "subject": "Fermeture de la boutique", "body": "Bonjour, la boutique sera fermée lundi."}
MOI = "boutique@exemple.test"
DESTINATAIRES = ["alix@exemple.test", "lila@exemple.test", "noe@exemple.test"]


def fiche(nom, adresse=None, **options):
    return Contact(id=nom, last_name=nom, email=adresse, **{"stage": "active", **options})


@pytest.fixture
async def boite(client, monkeypatch):
    await ranger(EmailAccount(id="boutique", email=MOI, provider="imap", imap_host="i.test",
                              imap_password="fictif", smtp_host="s.test"))
    boite = SimpleNamespace(send_message=AsyncMock(return_value="recu"),
                            lire_en_tetes_suivi=AsyncMock(return_value=([], [], False)))
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(boite, None)))
    monkeypatch.setattr(wt, "_constater_l_envoi", AsyncMock(return_value=". Copie retrouvée"))
    return boite


@pytest.fixture
async def carnet(boite):
    await ranger(
        fiche("Alix", " alix@exemple.test "), fiche("Alix bis", "ALIX@exemple.test"),
        fiche("Lila", DESTINATAIRES[1]), fiche("Noé", DESTINATAIRES[2], stage="contact"),
        fiche("Prochaine", "plus-tard@exemple.test", stage="discovery"), fiche("Zoé"),
        fiche("Éloi", "adresse-incomplète"), fiche("Malo", "autre@exemple.test", scope="project", scope_id="ailleurs"),
        fiche("Inès", "prive@exemple.test", scope="conversation", scope_id="autre-fil"),
    )
    for qui, etat in (("Noé", "sent"), ("Prochaine", "draft")):
        await ranger(Invoice(invoice_number=f"FACT-2026-{qui}", contact_id=qui, document_type="facture", status=etat,
                             due_date=datetime(2027, 1, 31)))
    return boite


async def proposer(client, monkeypatch, demande=DEMANDE, *mails):
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(*[("send_email", x) for x in mails or (MAIL,)]), flux_texte("Vérifie la carte.")])
    assert set(cartes) == {"send_email"}
    fil, carte = cartes["send_email"]["conversation_id"], cartes["send_email"]["confirmation"]
    retour = await client.get(f"/api/chat/conversations/{fil}/confirmations")
    assert retour.json()["confirmations"] == [carte]
    return appels, fil, carte


@pytest.mark.parametrize("demande", [
    DEMANDE, "Écris à tous mes clients pour la fermeture de lundi",
    "Un petit mot à toute ma clientèle, on ferme lundi", "Envoie un mail à tous les clients : on ferme lundi",
])
async def test_une_carte_puis_un_envoi(client, carnet, monkeypatch, demande):
    appels, fil, carte = await proposer(client, monkeypatch, demande, MAIL, MAIL)
    vue = carte["arguments"]
    assert vue["_confirmation_destination"]["account"] == MOI
    assert vue["subject"] == MAIL["subject"] and vue["body"] == MAIL["body"]
    assert not vue.get("to") and not vue.get("cc")
    cci = vue["_cci_ecran"]
    assert cci["adresses"] == DESTINATAIRES and cci["nombre"] == 3
    assert sorted(cci["sans_adresse"]) == ["Zoé", "Éloi"]
    assert "autre@" not in str(vue) and "prive@" not in str(vue) and "plus-tard@" not in str(vue)
    assert all(adresse not in str(appels) for adresse in DESTINATAIRES)
    carnet.send_message.assert_not_called()
    carnet.lire_en_tetes_suivi.assert_not_called()
    assert (await accord(client, "autre-fil", carte)).status_code == 404
    retour = (await accord(client, fil, carte)).json()["result"]
    assert "3 destinataires en copie cachée" in retour and "@" not in retour
    carnet.send_message.assert_awaited_once()
    mail = carnet.send_message.await_args.args[0]
    assert mail.to == mail.cc == [] and mail.bcc == DESTINATAIRES
    assert mail.subject == vue["subject"] and mail.body == vue["body"] and not mail.in_reply_to
    assert (await accord(client, fil, carte)).status_code == 404
    carnet.send_message.assert_awaited_once()
    async with get_session_context() as session:
        trace = (await session.execute(select(Activity).where(Activity.execution_id == carte["confirmation_id"]))).scalar_one()
        assert json.loads(trace.extra_data) == {"outcome": "envoyee", "receipt": "recu"}


async def test_refuser_ne_fait_rien(client, carnet, monkeypatch):
    _, fil, carte = await proposer(client, monkeypatch)
    assert (await accord(client, fil, carte, False)).json()["status"] == "cancelled"
    assert (await accord(client, fil, carte)).status_code == 404
    carnet.send_message.assert_not_called()


async def test_le_carnet_entier_et_une_seule_carte(client, boite, monkeypatch):
    from tests.test_093_carnet_de_trois_cents_clients import _garage

    async with get_session_context() as session:
        await _garage(session)
        lu = json.loads(await execute_read_contact({"query": "tous"}, session, "global"))
        assert "to=tous_mes_clients" in lu["consigne"]
    _, fil, carte = await proposer(client, monkeypatch)
    cci = carte["arguments"]["_cci_ecran"]
    assert cci["nombre"] == 248 and len(cci["sans_adresse"]) == 42
    assert "248 destinataires" in (await accord(client, fil, carte)).json()["result"]
    boite.send_message.assert_awaited_once()
    assert sorted(boite.send_message.await_args.args[0].bcc) == sorted(f"c{k}@exemple.test" for k in range(290) if k % 7)


@pytest.mark.parametrize("changement", ["compte", "adresse", "ajout", "statut", "dossier"])
async def test_la_carte_perimee_ne_part_pas(client, carnet, monkeypatch, changement):
    _, fil, carte = await proposer(client, monkeypatch)
    async with get_session_context() as session:
        if changement == "compte":
            (await session.get(EmailAccount, "boutique")).email = "autre@exemple.test"
        elif changement == "ajout":
            session.add(fiche("Ali", "ali@exemple.test"))
        elif changement == "dossier":
            (await session.get(Conversation, fil)).memory_scope = "all"
        elif changement == "statut":
            (await session.get(Contact, "Lila")).stage = "contact"
        else:
            (await session.get(Contact, "Lila")).email = "lise@exemple.test"
    rendu = (await accord(client, fil, carte)).json()["result"]
    assert "Aucun mail envoyé" in rendu and "nouvelle carte" in rendu
    carnet.send_message.assert_not_called()


@pytest.mark.parametrize(("demande", "options"), [
    ("Écris seulement à Noé", {"portee_clients": "selection"}), ("Écris à tous mes clients de Volx", {"portee_clients": "selection"}),
    ("Préviens tous mes clients sauf Noé", {"portee_clients": "selection"}), ("Quels sont tous mes clients ?", {"portee_clients": "aucun"}),
    ("N'écris pas à tous mes clients", {"portee_clients": "aucun"}), ("Envoie le devis à tous mes clients", {"piece_facturation": "ce_brouillon"}),
    (DEMANDE, {"cc": "copie@exemple.test"}), (DEMANDE, {"bcc": DESTINATAIRES}),
    (DEMANDE, {"_cci_ecran": {"adresses": ["autre@exemple.test"]}}), (DEMANDE, {"_cci_confirmee": {}}),
    (DEMANDE, {"to": ", ".join(DESTINATAIRES)}), (DEMANDE, {"subject": "Fermeture\nTo: autre@exemple.test"}),
    (DEMANDE, {"body": "  "}), (DEMANDE, {"body": "Bonjour alix@exemple.test et lila@exemple.test"}),
])
async def test_ni_extension_ni_divulgation(client, carnet, monkeypatch, demande, options):
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("send_email", {**MAIL, **options})), flux_texte("À préciser.")])
    assert not cartes
    carnet.send_message.assert_not_called()


async def test_aucun_client_joignable(client, boite, monkeypatch):
    await ranger(fiche("Alix"), fiche("Luc", "a@exemple.test,b@exemple.test"), fiche("Eva", "e@exemple.test", stage="contact"))
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [outils(("send_email", MAIL)), flux_texte("Aucune adresse.")])
    assert not cartes and "aucune adresse" in str(appels[-1]).lower()
    boite.send_message.assert_not_called()


async def test_aucune_liste_incomplete_sous_masque(client, carnet, monkeypatch):
    async with get_session_context() as session:
        session.add(OrigineDocumentaire(entity_type="contact", entity_id="Lila", documents='["fiches.xlsx"]'))
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [outils(("send_email", MAIL)), flux_texte("Il manque un accord.")])
    assert not cartes and "documents" in str(appels[-1])
    assert DESTINATAIRES[1] not in str(appels)
    carnet.send_message.assert_not_called()


async def test_la_reprise_corrige_les_cartes_individuelles(client, carnet, monkeypatch):
    individuels = [("send_email", {**MAIL, "to": a}) for a in DESTINATAIRES]
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        outils(*individuels), outils(("send_email", MAIL)), flux_texte("Voici la carte.")])
    assert "to=tous_mes_clients" in str(appels[1])
    fil = cartes["send_email"]["conversation_id"]
    assert len((await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]) == 1
    assert cartes["send_email"]["confirmation"]["arguments"]["_cci_ecran"]["nombre"] == 3
    carnet.send_message.assert_not_called()


def test_selection_et_guidage():
    for phrase in (DEMANDE, "Écris à tous mes clients", "Un mot à toute ma clientèle pour mes congés"):
        assert {"courrier", "memoire", "agenda"} <= domaines_demandes([SimpleNamespace(role="user", content=phrase)])
    assert "to=tous_mes_clients" in capacites_outils(["send_email", "read_contact"])
    assert "to=tous_mes_clients" not in capacites_outils(["read_contact"])
    assert "tous_mes_clients" in wt.SEND_EMAIL_TOOL["function"]["parameters"]["properties"]["to"]["description"]


@pytest.mark.parametrize("canal", ["imap", "gmail", "outlook"])
async def test_les_adresses_ne_partent_que_dans_la_copie_cachee(client, carnet, monkeypatch, canal):
    from app.services.email.gmail_provider import GmailProvider
    from app.services.email.imap_smtp_provider import ImapSmtpProvider
    from app.services.email.microsoft_provider import MicrosoftEmailProvider

    _, fil, carte = await proposer(client, monkeypatch)
    if canal == "imap":
        fournisseur = ImapSmtpProvider(MOI, "fictif", "i.test", smtp_host="s.test")
        fournisseur.resolve_folder_for_label = AsyncMock(return_value=None)
        smtp = AsyncMock(return_value=({}, "OK"))
        monkeypatch.setattr("aiosmtplib.send", smtp)
    elif canal == "gmail":
        fournisseur = GmailProvider("fictif")
        requete = AsyncMock(return_value={"id": "message"})
        fournisseur._service._request = requete
    else:
        fournisseur = MicrosoftEmailProvider("fictif", "boutique")
        graph = SimpleNamespace(objet=AsyncMock(return_value={"id": "lettre"}), requete=AsyncMock())
        fournisseur._graph = graph
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    assert "3 destinataires en copie cachée" in (await accord(client, fil, carte)).json()["result"]
    if canal == "outlook":
        graph.objet.assert_awaited_once()
        data = graph.objet.await_args.kwargs["corps"]
        assert [d["emailAddress"]["address"] for d in data["bccRecipients"]] == DESTINATAIRES
        assert data["toRecipients"] == data["ccRecipients"] == []
        graph.requete.assert_awaited_once_with("POST", "/me/messages/lettre/send", envoi=True)
    else:
        if canal == "gmail":
            requete.assert_awaited_once()
            assert requete.await_args.args == ("POST", "users/me/messages/send")
            message = message_from_bytes(base64.urlsafe_b64decode(requete.await_args.kwargs["json_data"]["raw"]))
            assert message["Bcc"].split(", ") == DESTINATAIRES
        else:
            smtp.assert_awaited_once()
            assert smtp.await_args.kwargs["recipients"] == DESTINATAIRES
            message = smtp.await_args.args[0]
            assert "Bcc" not in message and not any(a in message.as_string() for a in DESTINATAIRES)
        assert not message["To"] and not message["Cc"] and not message["In-Reply-To"]


@pytest.mark.parametrize("demande", [
    "Écris à tous mes clients à Volx", "Préviens tous mes clients fidèles",
    "Un mail à tous mes clients qui ont réservé", "Préviens tous mes clients, sauf Simon.",
    "Dis à Noé combien j'ai de mails de tous mes clients",
    "Donne-moi la liste des mails de tous mes clients",
    "Écris à tous mes clients ayant commandé", "Envoie à tous mes clients du quartier",
    "Montre-moi le mail envoyé à tous mes clients", "Retrouve le courrier adressé à tous mes clients",
    "Lis le message que j'ai écrit à tous mes clients", "As-tu envoyé le mail à tous mes clients ?",
    "Pas de mail à mes clients. Ils doivent le savoir.",
    "Je ne veux plus écrire à tous mes clients", "Écris à tous mes clients, à l'exception de Zoé",
])
def test_un_sous_groupe_ou_une_lecture_ne_devient_pas_toute_la_clientele(demande):
    from app.services.mail_aux_clients import demande_collective

    assert not demande_collective(demande)


async def test_une_carte_ne_montre_pas_les_adresses_d_un_autre_perimetre(client, carnet, monkeypatch):
    _, fil, carte = await proposer(client, monkeypatch)
    async with get_session_context() as session:
        (await session.get(Conversation, fil)).memory_scope = "all"
    retour = await client.get(f"/api/chat/conversations/{fil}/confirmations")
    assert retour.json()["confirmations"] == []
    assert "Aucun mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    carnet.send_message.assert_not_called()


async def test_le_fil_ne_recupere_pas_une_liste_ancienne(client, carnet, monkeypatch):
    _, fil, carte = await proposer(client, monkeypatch)
    async with get_session_context() as session:
        (await session.get(Contact, "Lila")).email = "lise@exemple.test"
    retour = await client.get(f"/api/chat/conversations/{fil}/confirmations")
    assert "lila@" not in retour.text and "lise@" not in retour.text
    assert "Aucun mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    carnet.send_message.assert_not_called()


@pytest.mark.parametrize("demande", [
    "Un mail à tous mes clients : changement d’adresse",
    "Avertir la clientèle, notre adresse change", "Prévenir mes clients de la fermeture du magasin",
    "Dis à tous mes clients qu’on sera absents", "Écris à tous mes clients pour les prévenir du déménagement",
    "Préviens tous mes clients en copie cachée",
    "Mes clients doivent le savoir. Tu peux leur écrire à tous ?",
    "Je ne veux pas que les clients viennent pour rien. Tu peux leur envoyer un petit mail à tous ?",
    "J’ai changé de local. Il faudrait que tous mes clients le sachent.",
    "previEN tou mé clien kon démenage", "Di a tou mé clien ke je ferm",
    "Je n’ouvre pas lundi. Peux-tu avertir tous nos clients ?",
])
def test_une_annonce_a_toute_la_clientele(demande):
    from app.services.mail_aux_clients import demande_collective

    assert demande_collective(demande)
    assert {"courrier", "memoire", "agenda"} <= domaines_demandes([SimpleNamespace(role="user", content=demande)])


@pytest.mark.parametrize("changement", ["contact", "compte", "dossier"])
async def test_changement_pendant_la_connexion(client, carnet, monkeypatch, changement):
    _, fil, carte = await proposer(client, monkeypatch)

    retenues = []

    async def ouvrir(session):
        # Le fournisseur peut garder les objets du compte et du fil en mémoire.
        retenues.extend([await session.get(EmailAccount, "boutique"), await session.get(Conversation, fil)])
        async with get_session_context() as autre:
            if changement == "compte":
                (await autre.get(EmailAccount, "boutique")).email = "autre@exemple.test"
            elif changement == "dossier":
                (await autre.get(Conversation, fil)).project_id = "ailleurs"
            else:
                (await autre.get(Contact, "Lila")).email = "lise@exemple.test"
        return carnet, None

    monkeypatch.setattr(wt, "_get_email_provider", ouvrir)
    assert "Aucun mail envoyé" in (await accord(client, fil, carte)).json()["result"]
    carnet.send_message.assert_not_called()


async def test_une_fiche_masquee_d_un_autre_dossier_ne_bloque_pas_ce_carnet(client, carnet, monkeypatch):
    async with get_session_context() as session:
        session.add(OrigineDocumentaire(entity_type="contact", entity_id="Malo", documents='["ailleurs.xlsx"]'))
    appels, fil, carte = await proposer(client, monkeypatch)
    assert carte["arguments"]["_cci_ecran"]["nombre"] == 3
    assert "ailleurs.xlsx" not in str(appels) and "autre@exemple.test" not in str(carte)
    assert "3 destinataires en copie cachée" in (await accord(client, fil, carte)).json()["result"]


@pytest.mark.parametrize("options", [
    {"body": "Nous écrire à Alix&#64;exemple.test", "is_html": True},
    {"body": "Bonjour, <b>lila@</b>exemple.test", "is_html": True},
    {"subject": "Nos adresses", "body": "Les clients sont ALIX@EXEMPLE.TEST"},
])
async def test_aucune_adresse_de_client_dans_le_texte_visible(client, carnet, monkeypatch, options):
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        outils(("send_email", {**MAIL, **options})), flux_texte("Texte à revoir.")])
    assert not cartes
    carnet.send_message.assert_not_called()


async def test_deux_messageries_sans_choix_ne_donnent_pas_de_carte(client, carnet, monkeypatch):
    await ranger(EmailAccount(id="bis", email="bis@exemple.test", provider="imap", imap_host="i.test",
                              imap_password="fictif", smtp_host="s.test"))
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        outils(("send_email", MAIL)), flux_texte("Choisis un compte.")])
    assert not cartes
    carnet.send_message.assert_not_called()


async def test_un_refus_partiel_ne_vaut_pas_un_envoi_complet(client, carnet, monkeypatch):
    from app.services.email.imap_smtp_provider import ImapSmtpProvider

    _, fil, carte = await proposer(client, monkeypatch)
    fournisseur = ImapSmtpProvider(MOI, "fictif", "i.test", smtp_host="s.test")
    fournisseur.resolve_folder_for_label = AsyncMock(return_value=None)
    smtp = AsyncMock(return_value=({DESTINATAIRES[0]: (550, "Adresse inconnue")}, "OK"))
    monkeypatch.setattr("aiosmtplib.send", smtp)
    monkeypatch.setattr(wt, "_get_email_provider", AsyncMock(return_value=(fournisseur, None)))
    rendu = (await accord(client, fil, carte)).json()["result"]
    assert "2 adresses sur 3" in rendu and "refus" in rendu and "Ne renvoie pas" in rendu
    assert "E-mail envoyé" not in rendu
    assert DESTINATAIRES[0] in rendu and all(a not in rendu for a in DESTINATAIRES[1:])
    assert (await accord(client, fil, carte)).status_code == 404
    smtp.assert_awaited_once()
    async with get_session_context() as session:
        trace = (await session.execute(select(Activity).where(Activity.execution_id == carte["confirmation_id"]))).scalar_one()
        assert json.loads(trace.extra_data)["outcome"] == "indeterminee"
