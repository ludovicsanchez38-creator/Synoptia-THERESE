"""j-courrier-017. Rappel personnel, premier envoi et relance du reste dû."""

from datetime import date, timedelta
from io import BytesIO

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact
from app.models.schemas import CreateInvoiceRequest
from app.routers import invoices
from app.services import relances_factures
from pypdf import PdfReader

from tests import test_094_pdf_au_mail as pdf
from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_paiements import verser

boite = pdf.boite
ADRESSE = "odette.jacquet@exemple.test"
RAPPELS = [
    "mme jacquet : sa bergère est finie et le paiement en deux fois me va, écris-lui. demain 9 h 30, rappel pour la housser",
    "La bergère de Madame Jacquet est finie, et je crois que c'est la plus belle de l'année. Écris-lui qu'elle l'attend "
    "et que oui, elle peut me régler en deux fois. Et toi, demain à 9 h 30, rappelle-moi de la mettre sous housse",
    "Tu lui confirmes que c'est prêt et que je suis d'accord pour les deux versements ? Demain à 9 h 30, "
    "note-moi de housser le fauteuil de Mme Jacquet.",
    "Odette peut étaler son paiement en deux fois. Dis-lui par mail et rappelle-moi demain à 9 h 30 de mettre la housse.",
    "mets la housse demain 9h30 pense bete. madame jacquet di lui par mail ok pour payé en 2 foi le fauteuil et fini",
]
BERGERE = {"to": ADRESSE, "subject": "Votre bergère",
           "body": "Votre bergère est prête. Vous pouvez me régler en deux fois."}


async def facture(fiche, prix):
    async with get_session_context() as session:
        return await invoices.create_invoice(CreateInvoiceRequest(
            document_type="facture", contact_id=fiche,
            lines=[{"description": "Fauteuil", "quantity": 1, "unit_price_ht": prix, "tva_rate": 20}]), session)


@pytest.fixture
async def cliente(client):
    (fiche,) = await ranger(Contact(first_name="Odette", last_name="Jacquet", email=ADRESSE, address="2 rue des Essais"))
    ancienne = await pdf.emettre(await facture(fiche, 100))
    assert (await verser(client, ancienne, 120, 120)).status_code == 200
    return ancienne


@pytest.mark.parametrize("demande", RAPPELS)
async def test_le_mail_et_le_rappel_ont_chacun_leur_accord(client, boite, cliente, monkeypatch, demande):
    demain = (date.today() + timedelta(days=1)).isoformat()
    rappel = {"type": "rappel", "texte": "Mettre la bergère sous housse", "heure": "09:30", "date": demain}
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("send_email", BERGERE), ("programmer", rappel)), flux_texte("Vérifie le rappel et le mail.")])
    assert set(cartes) == {"send_email", "programmer"}
    fil = cartes["programmer"]["conversation_id"]
    assert cartes["send_email"]["conversation_id"] == fil
    assert (await client.get("/api/programmations")).json() == []
    await pdf.accord(client, fil, cartes["programmer"]["confirmation"])
    programme, = (await client.get("/api/programmations")).json()
    assert programme["genre"] == "rappel" and "09:30" in str(programme) and demain in str(programme)
    boite.send_message.assert_not_called()
    assert "envoyé" in (await pdf.accord(client, fil, cartes["send_email"]["confirmation"])).json()["result"]
    boite.send_message.assert_awaited_once()
    mail = boite.send_message.await_args.args[0]
    assert mail.to == [ADRESSE] and mail.body == BERGERE["body"] and not mail.attachments


async def test_le_tri_ne_consulte_pas_la_demande():
    assert not relances_factures.est_une_relance(object(), BERGERE)
    await relances_factures.preparer(dict(BERGERE), None, "fil", object())


@pytest.mark.parametrize("demande,formule", [
    ("envoie-la", "à régler par virement"),
    ("envoie-la", "merci de régler par virement"),
    ("envoie-la", "par virement"),
    ("Odette attend la note par courrier électronique.", "à payer à réception"),
    ("Ce que tu viens de chiffrer pour la bergère, hop, dans sa boîte !", "veuillez régler par virement"),
    ("fé suivre a madam jaké sa factur", "merci de payer par virement"),
])
async def test_la_facture_neuve_a_son_propre_montant(client, boite, cliente, monkeypatch, demande, formule):
    piece = await facture(cliente.contact_id, 860)
    mail = {"to": "client", "subject": "Votre facture", "piece_facturation": piece.invoice_number,
            "body": f"Bonjour, voici la facture de votre bergère, 1 032 € TTC, {formule}."}
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("send_email", mail)), flux_texte("Vérifie le PDF.")])
    assert set(cartes) == {"send_email"}
    fil, carte = cartes["send_email"]["conversation_id"], cartes["send_email"]["confirmation"]
    vue = carte["arguments"]["_piece_ecran"]
    assert vue["emission"] is True and "1 032,00" in " ".join(vue["montant"].split())
    assert (await pdf.lire(piece.id)).status == "draft"
    apercu = (await client.get(pdf.url(fil, carte))).content
    texte = " ".join(PdfReader(BytesIO(apercu)).pages[0].extract_text().split())
    assert "1 032,00" in texte and vue["nom"][:-4] in texte
    boite.send_message.assert_not_called()
    assert "envoyé" in (await pdf.accord(client, fil, carte)).json()["result"]
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert envoi.to == [ADRESSE] and envoi.attachments == [(vue["nom"], apercu, "application/pdf")]
    assert (await pdf.lire(piece.id)).status == "sent" and (await pdf.lire(cliente.id)).status == "paid"


@pytest.mark.parametrize("montant", ["120 €", "1 032 USD", "1 032,01 euros", "860 € TTC", "200 € de TVA"])
async def test_le_premier_mail_ne_peut_reclamer_le_prix_d_une_autre_facture(client, boite, cliente, monkeypatch, montant):
    piece = await facture(cliente.contact_id, 860)
    mail = {"to": "client", "subject": "Votre facture", "piece_facturation": piece.invoice_number,
            "body": f"Bonjour, voici la facture de votre bergère. Merci de régler {montant}."}
    _, cartes, _ = await _jouer(client, monkeypatch, "envoie-la", [outils(("send_email", mail)), flux_texte("À revoir.")])
    assert not cartes and (await pdf.lire(piece.id)).status == "draft"
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("reference", [True, False])
async def test_la_dette_soldee_reste_protegee_sans_mot_de_relance_dans_la_demande(client, boite, cliente, monkeypatch, reference):
    mail = {"to": ADRESSE, "subject": "Votre facture", "body": "Merci de régler 120 euros."}
    if reference:
        mail["subject"] += " " + cliente.invoice_number
    _, cartes, _ = await _jouer(client, monkeypatch, "Écris à Odette.", [outils(("send_email", mail)), flux_texte("À revoir.")])
    assert not cartes
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("montant", ["462 €", "460 USD", "46,00 euros", "99 € HT", "76 € de TVA"])
async def test_montant_faux_meme_au_tout_premier_mail(client, boite, monkeypatch, montant):
    piece = await pdf.creer()
    mail = {"to": "client", "subject": "Pose", "piece_facturation": piece.invoice_number,
            "body": f"Votre facture de {montant} à régler par virement."}
    _, cartes, _ = await _jouer(client, monkeypatch, "Envoie-la à Zoé.", [
        outils(("send_email", mail)), flux_texte("Vérifie.")])
    assert not cartes
    assert (await pdf.lire(piece.id)).status == "draft"
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("cas", ["payee", "absente", "mauvaise_adresse", "montant_faux", "autre_piece", "sans_numero"])
async def test_la_relance_designee_reste_verifiee_sans_formule_convenue(client, boite, cliente, monkeypatch, cas):
    ouverte = await pdf.emettre(await facture(cliente.contact_id, 860))
    mail = {"to": ADRESSE, "subject": "Bergère", "body": "Il manque encore 1 032 €.",
            "relance_facture": ouverte.invoice_number}
    if cas == "payee":
        mail.update(relance_facture=cliente.invoice_number, body="Il manque encore 120 €.")
    elif cas == "absente":
        mail.update(relance_facture="FACT-1999-001", to="absente@exemple.test")
    elif cas == "mauvaise_adresse":
        mail.update(to="autre@exemple.test")
    elif cas == "montant_faux":
        mail.update(body="Il manque encore 1 032,01 €.")
    elif cas == "autre_piece":
        mail.update(piece_facturation=(await facture(cliente.contact_id, 860)).invoice_number)
    elif cas == "sans_numero":
        mail.update(relance_facture="")
    _, cartes, _ = await _jouer(client, monkeypatch, "Un petit mot à Odette.", [
        outils(("send_email", mail)), flux_texte("Vérifie.")])
    assert not cartes
    boite.send_message.assert_not_called()


async def test_une_relance_sans_formule_convenue_est_controlee_jusqu_au_clic(client, boite, cliente, monkeypatch):
    ouverte = await pdf.emettre(await facture(cliente.contact_id, 860))
    assert (await verser(client, ouverte, 32, 1032)).status_code == 200
    mail = {"to": ADRESSE, "subject": "Bergère", "body": "Il manque encore 1 000 €.",
            "relance_facture": ouverte.invoice_number}
    appels, cartes, _ = await _jouer(client, monkeypatch, "Un petit mot à Odette.", [
        outils(("send_email", mail)), flux_texte("Vérifie le montant.")])
    fil, carte = cartes["send_email"]["conversation_id"], cartes["send_email"]["confirmation"]
    assert (await verser(client, ouverte, 1000, 1000)).status_code == 200
    assert "Aucun mail envoyé" in (await pdf.accord(client, fil, carte)).json()["result"]
    boite.send_message.assert_not_called()
    outil = next(o["function"] for o in appels[0]["tools"] if o["function"]["name"] == "send_email")
    assert "relance_facture" in outil["parameters"]["properties"]


@pytest.mark.parametrize("demande", [
    "envoie-la",
    "C’est bon pour moi, transmets-la à Odette.",
    "Direction sa boîte aux lettres, avec les modalités de règlement.",
    "elle doi lavoir par mail",
])
async def test_le_brouillon_du_fil_garde_son_pdf_au_second_message(client, boite, monkeypatch, demande):
    from tests import test_094_mail_apres_brouillon as creation

    _, fil, premiere = await creation.preparer(client, monkeypatch, "seul", ancienne=True)
    premier_accord = await pdf.accord(client, fil, premiere)
    assert "créé" in premier_accord.json()["result"] and not premier_accord.json().get("confirmations")
    creation.reprendre(client, monkeypatch, fil)
    mail = {**creation.MAIL, "joindre_pdf": "facture", "body": "Votre facture de 1 032 € à régler par virement."}
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("send_email", mail)), flux_texte("Vérifie le PDF et l’adresse.")])
    assert set(cartes) == {"send_email"} and cartes["send_email"]["conversation_id"] == fil
    carte = cartes["send_email"]["confirmation"]
    apercu = (await client.get(pdf.url(fil, carte))).content
    page = PdfReader(BytesIO(apercu)).pages[0]
    texte = " ".join(page.extract_text().split())
    assert len(page.images) == 1 and creation.PAPIER in texte and "1 032,00" in texte and "Bergère" in texte
    boite.send_message.assert_not_called()
    assert "envoyé" in (await pdf.accord(client, fil, carte)).json()["result"]
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert envoi.to == [creation.ADRESSE] and len(envoi.attachments) == 1 and envoi.attachments[0][1] == apercu

@pytest.mark.parametrize("objet,corps", [
    ("Rappel pour le retrait", "Le règlement en deux fois est accepté."),
    ("Rappel de l’horaire", "Vous pouvez régler en deux fois."),
    ("Votre paiement", "Petit rappel, nous ouvrons à 9 h."),
])
def test_un_rappel_d_horaire_ne_reclame_pas_un_reglement(objet, corps):
    assert not relances_factures.est_une_relance("", {"subject": objet, "body": corps})


async def test_un_devis_emis_ne_vaut_pas_la_facture_designee(client, boite, monkeypatch):
    facture = await pdf.emettre(await pdf.creer())
    async with get_session_context() as session:
        devis = await invoices.create_invoice(CreateInvoiceRequest(
            document_type="devis", contact_id=facture.contact_id, lines=[pdf.POSE, pdf.BOIS]), session)
    devis = await pdf.emettre(devis)
    mail = {**pdf.MESSAGE, "body": "Il manque 460 €.", "relance_facture": facture.invoice_number,
            "piece_facturation": devis.invoice_number}
    _, cartes, _ = await _jouer(client, monkeypatch, "Écris à Zoé.", [
        outils(("send_email", mail)), flux_texte("Vérifie.")])
    assert not cartes
    boite.send_message.assert_not_called()
