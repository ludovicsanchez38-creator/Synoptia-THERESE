"""j-courrier-016. Une facture reçue par mail peut se transmettre dans le corps du message."""

from unittest.mock import AsyncMock

import pytest
from app.services import pdf_au_mail
from app.services.changements import Refus

from tests import test_094_pdf_au_mail as pdf
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_093_texte_d_un_mail import _dto

boite = pdf.boite
TRANSFERTS = [
    ("Les Étoffes Valmorin m'ont envoyé leur facture par mail et Irène, qui tient ma compta, "
     "la réclame depuis ce matin. Passe-la-lui, veux-tu", "Étoffes Valmorin", "irene@cabinet.test"),
    ("batteries cap nord a envoyé sa facture, mon comptable la veut", "Batteries Cap Nord", "etienne@cabinet.test"),
    ("Je viens de recevoir la note de Papeterie du Pont. Maëlle en a besoin pour les comptes, fais suivre.",
     "Papeterie du Pont", "maelle@cabinet.test"),
    ("Envoie la facture de Froid Express à mon comptable, elle est dans ma boîte.", "Froid Express", "paul@cabinet.test"),
    ("Il m'a transmis son devis signé et sa facture. Le dernier mail de Linge Vert, copie-le à la compta.",
     "Linge Vert", "compta@cabinet.test"),
    ("transmè a ma contable le mail ou lino ma anvoyé sa factur", "Lino", "lise@cabinet.test"),
]


@pytest.mark.parametrize("demande,entreprise,adresse", TRANSFERTS)
async def test_la_facture_recue_arrive_chez_le_comptable(client, boite, monkeypatch, demande, entreprise, adresse):
    texte = f"{entreprise} - N° 4471. Total TTC 1 284,60 €. Échéance au 15 janvier."
    recu = _dto("m1", "Facture 4471", "fournisseur@exemple.test", corps=texte)
    boite.list_messages = AsyncMock(return_value=([recu], None))
    boite.get_message = AsyncMock(return_value=recu)
    mail = {"to": adresse, "subject": f"Transfert de la facture de {entreprise}", "body": "Bonjour,\n\n" + texte}
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("search_emails", {"query": entreprise})), outils(("send_email", mail)), flux_texte("Vérifie le transfert.")])
    assert texte in str(appels[1]["messages"])
    assert set(cartes) == {"send_email"}
    fil, carte = cartes["send_email"]["conversation_id"], cartes["send_email"]["confirmation"]
    assert carte["arguments"]["to"] == adresse and texte in carte["arguments"]["body"]
    assert "_piece_ecran" not in carte["arguments"]
    boite.send_message.assert_not_called()
    assert "envoyé" in (await pdf.accord(client, fil, carte)).json()["result"]
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert envoi.to == [adresse] and texte in envoi.body and not envoi.attachments


async def test_sans_piece_locale_la_demande_n_est_pas_lue():
    mail = {"to": "irene@cabinet.test", "subject": "Facture fournisseur", "body": "Le texte du fournisseur."}
    await pdf_au_mail.preparer(mail, None, "fil", object())
    assert pdf_au_mail.PRIVE not in mail


@pytest.mark.parametrize("champs", [
    {"body": "Voici la facture en pièce jointe."},
    {"body": "<p>Ci-<b>joint</b> la facture</p>", "is_html": True},
    {"subject": "Devis en PJ"},
    {"piece_facturation": ""},
    {"to": "client"},
    {"attachments": ["devis.pdf"]},
    {"attachment": "devis.pdf"},
    {"piece_jointe": "devis.pdf"},
])
async def test_la_piece_annoncee_par_l_outil_ne_peut_manquer(champs):
    mail = {"to": "irene@cabinet.test", "subject": "Pose", "body": "Bonjour Irène", **champs}
    with pytest.raises(Refus, match="piece_facturation"):
        await pdf_au_mail.preparer(mail, None, "fil", "Passe-la-lui")


@pytest.mark.parametrize("genre", ["facture", "devis", "", "autre", None])
async def test_la_piece_demandee_ne_depend_pas_des_mots_de_la_personne(client, boite, monkeypatch, genre):
    mail = {"to": pdf.CLIENT, "subject": "Pose", "body": "Bonjour Zoé", "joindre_pdf": genre}
    _, cartes, _ = await _jouer(client, monkeypatch, "Elle l’attend.", [
        outils(("send_email", mail)), flux_texte("Vérifie le document.")])
    assert not cartes
    boite.send_message.assert_not_called()


async def test_le_genre_annonce_doit_etre_celui_du_pdf(client, boite, monkeypatch):
    facture = await pdf.creer()
    mail = {**pdf.MESSAGE, "joindre_pdf": "devis", "piece_facturation": facture.invoice_number}
    _, cartes, _ = await _jouer(client, monkeypatch, "Elle l’attend.", [
        outils(("send_email", mail)), flux_texte("Vérifie le document.")])
    assert not cartes
    assert (await pdf.lire(facture.id)).status == "draft"
    boite.send_message.assert_not_called()


async def test_le_type_et_la_reference_sont_verifies_avant_l_accord(client, boite, monkeypatch):
    devis = await pdf.creer("devis")
    fil, carte = await pdf.proposer(client, monkeypatch, devis, joindre_pdf="devis")
    assert carte["arguments"]["_piece_ecran"]["genre"] == "devis"
    assert "joindre_pdf" not in carte["arguments"]
    assert (await pdf.accord(client, fil, carte, False)).json()["status"] == "cancelled"
    boite.send_message.assert_not_called()


async def test_la_carte_apres_creation_accepte_aussi_le_type_declare(client, boite, monkeypatch):
    from tests import test_094_mail_apres_brouillon as creation

    mail = {**creation.MAIL, "joindre_pdf": "facture"}
    appels, fil, carte = await creation.preparer(client, monkeypatch, "ensemble", mail=mail)
    outil = next(o["function"] for o in appels[0]["tools"] if o["function"]["name"] == "send_email")
    assert set(outil["parameters"]["properties"]["joindre_pdf"]["enum"]) == {"devis", "facture"}
    suite, = (await pdf.accord(client, fil, carte)).json()["confirmations"]
    assert suite["arguments"]["_piece_ecran"]["genre"] == "facture"
    assert (await pdf.accord(client, fil, suite, False)).json()["status"] == "cancelled"
    boite.send_message.assert_not_called()


async def test_un_appel_sans_carte_ne_perd_pas_le_pdf_au_transport(boite):
    from app.models.database import get_session_context
    from app.services.workspace_tools import _send_email

    async with get_session_context() as session:
        resultat = await _send_email({**pdf.MESSAGE, "to": pdf.CLIENT, "joindre_pdf": "devis"}, session)
    assert "Aucun mail envoyé" in resultat
    boite.send_message.assert_not_called()


async def test_une_demande_en_fin_de_mail_n_annule_pas_sa_propre_piece():
    mail = {"to": pdf.CLIENT, "subject": "Pose",
            "body": "Ci-joint le devis. Merci de me transmettre une copie signée en pièce jointe."}
    with pytest.raises(Refus, match="piece_facturation"):
        await pdf_au_mail.preparer(mail, None, "fil", "Réponds")
