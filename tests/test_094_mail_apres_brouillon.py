"""j-factures-010. Le brouillon puis le mail et son PDF, chacun à son accord."""

from io import BytesIO
from unittest.mock import AsyncMock

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, EmailAccount, Invoice
from app.models.schemas import CreateInvoiceRequest, MarkPaidRequest
from app.routers import invoices
from app.services import tool_confirmations, user_profile, workspace_tools
from fastapi import HTTPException
from pypdf import PdfReader
from sqlmodel import select

from tests.test_092_relance_annoncee_sans_outil import _jouer, _noms_offerts, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_iban import FR, PAPIER, enregistrer
from tests.test_094_logo_pdf import _image
from tests.test_094_pdf_au_mail import accord, boite, emettre, lire, url  # noqa: F401

DEMANDE = ("Fais la facture de la bergère de Mme Jacquet, 860 € HT avec la TVA à 20 %, "
           "et envoie-la-lui par mail. Je veux y voir mon logo et mon IBAN")
ADRESSE = "odette.jacquet@mail.test"
VELO = "odette.fiquet@mail.test"
DERAILLEUR = "Fais une facture à Odette Fiquet : réparation d'un dérailleur, 45 € HT. Je veux mon logo et mon IBAN dessus"
LIGNE = {"description": "Bergère", "quantity": 1, "unit_price_ht": 860, "tva_rate": 20}
MAIL = {"to": "client", "piece_facturation": "ce_brouillon", "subject": "Votre bergère",
        "body": "Bonjour, votre facture de 1 032,00 € TTC est jointe à ce message."}


async def ancienne_facture(contact, nom):
    ligne = ({"description": "Location", "quantity": 1, "unit_price_ht": 150, "tva_rate": 20} if nom == "Fiquet" else
             {"description": "Tissu tendu au mur, chambre, le m²", "quantity": 14, "unit_price_ht": 62, "tva_rate": 10})
    async with get_session_context() as session:
        ancienne = await invoices.create_invoice(CreateInvoiceRequest(document_type="facture", contact_id=contact, lines=[ligne]), session)
    emise = await emettre(ancienne)
    async with get_session_context() as session:
        montant = emise.total_ttc
        await invoices.mark_invoice_paid(emise.id, MarkPaidRequest(montant=montant, reste_attendu=montant), session)


async def preparer(client, monkeypatch, mode, demande=DEMANDE, *, adresse=ADRESSE, piece="facture", mail=MAIL, profil=True, ancienne=False):
    monkeypatch.setattr(invoices, "get_cached_profile", user_profile.get_cached_profile)
    await enregistrer(client, **({"iban": FR, "logo": _image("red")} if profil else {}))
    nom = "Fiquet" if "Fiquet" in demande else "Jacquet"
    rue = "18 rue de la Plage, 76400 Fécamp" if nom == "Fiquet" else "9 impasse des Lilas, 71520 Matour"
    (contact,) = await ranger(Contact(first_name="Odette", last_name=nom, address=rue, email=adresse))
    if ancienne:
        await ancienne_facture(contact, nom)
    ligne = LIGNE if nom == "Jacquet" else {**LIGNE, "description": "Réparation d’un dérailleur", "unit_price_ht": 45}
    creation = {"document_type": piece, "contact_id": contact, "lines": [ligne]}
    un = ("create_invoice", creation)
    deux = ("send_email", mail)
    flux = {
        "seul": [outils(un)],
        "champ": [outils(("create_invoice", {**creation, "preparer_envoi": True}))],
        "ensemble": [outils(un, deux)],
        "inverse": [outils(deux, un)],
        "successifs": [outils(un), outils(deux)],
    }
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        *flux[mode], flux_texte("Vérifie ton brouillon.")])
    assert "create_invoice" in _noms_offerts(appels[0])
    assert set(cartes) == {"create_invoice"}
    carte = cartes["create_invoice"]
    return appels, carte["conversation_id"], carte["confirmation"]


@pytest.mark.parametrize("mode", ["ensemble", "successifs", "champ", "inverse"])
async def test_la_facture_et_son_mail_ne_demandent_aucune_relance(client, monkeypatch, boite, mode):  # noqa: F811
    appels, fil, carte = await preparer(client, monkeypatch, mode)
    async with get_session_context() as session:
        assert not (await session.execute(select(Invoice))).scalars().all()
    boite.send_message.assert_not_called()
    reponse = await accord(client, fil, carte)
    assert "send_email" in _noms_offerts(appels[0])
    assert "preparer_envoi" in str(appels[0]["tools"])
    assert "_mail_apres_brouillon" not in str(carte) and "preparer_envoi" not in str(carte)
    assert reponse.status_code == 200 and "créé" in reponse.json()["result"]
    suite = reponse.json().get("confirmations")
    assert suite and len(suite) == 1 and suite[0]["tool_name"] == "send_email"
    mail = suite[0]
    assert mail["arguments"]["to"] == ADRESSE
    if mode != "champ":
        assert mail["arguments"]["subject"] == MAIL["subject"] and mail["arguments"]["body"] == MAIL["body"]
    vue = mail["arguments"]["_piece_ecran"]
    assert vue["emission"] is True and "1 032,00" in " ".join(vue["montant"].split())
    assert "_pdf_confirme" not in str(mail)
    assert FR not in str(appels) and PAPIER not in str(appels) and _image("red") not in str(appels)
    async with get_session_context() as session:
        piece = (await session.execute(select(Invoice))).scalars().one()
        assert piece.status == "draft" and piece.total_ttc == 1032
        identifiant = piece.id
    attente = (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    assert [c["arguments"] for c in attente] == [mail["arguments"]]
    contenu = (await client.get(url(fil, mail))).content
    page = PdfReader(BytesIO(contenu)).pages[0]
    texte = " ".join(page.extract_text().split())
    assert PAPIER in texte and "1 032,00" in texte and len(page.images) == 1
    boite.send_message.assert_not_called()
    assert "télécharge le PDF ensuite" not in reponse.json()["result"]
    assert "envoyé" in (await accord(client, fil, mail)).json()["result"]
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert envoi.to == [ADRESSE] and envoi.attachments == [(vue["nom"], contenu, "application/pdf")]
    assert (await lire(identifiant)).status == "sent"
    assert (await accord(client, fil, mail)).status_code == 404


@pytest.mark.parametrize("demande", [
    DERAILLEUR,
    "Dérailleur remis en état pour Odette Fiquet, 45 euros hors taxes. Facture avec mon emblème et mes coordonnées bancaires.",
    "Sur la facture de Mme Fiquet, garde mon logo et mon compte. Réparation du dérailleur à 45 € HT.",
    "Pour Odette Fiquet, facture la réparation du dérailleur, 45 € HT, avec mon en-tête et mon IBAN.",
])
async def test_la_reponse_sait_ce_qui_est_imprime_sans_lire_le_compte(client, monkeypatch, boite, demande):  # noqa: F811
    appels, fil, carte = await preparer(client, monkeypatch, "seul", demande, adresse=VELO)
    consigne = appels[-1]["messages"][-1]["content"].lower()
    assert "logo" in consigne and "iban" in consigne and "imprim" in consigne
    assert PAPIER not in str(appels) and FR not in str(appels) and _image("red") not in str(appels)
    assert not (await accord(client, fil, carte)).json().get("confirmations")
    async with get_session_context() as session:
        facture = (await session.execute(select(Invoice))).scalars().one()
        assert facture.status == "draft" and facture.total_ttc == 54
    boite.send_message.assert_not_called()
    assert "Logo présent" in str(appels[0]["messages"]) and "IBAN présent" in str(appels[0]["messages"])
    assert "logo" in carte["arguments"]["a_savoir"].lower() and "IBAN" in carte["arguments"]["a_savoir"]


@pytest.mark.parametrize("demande", [
    "Mme Jacquet, bergère à 860 € HT et 20 % de TVA. Transmets-lui sa facture avec mon logo et mon IBAN.",
    "Avec mon en-tête et mon compte, facture la bergère de Mme Jacquet 860 € hors taxes, TVA 20 %, et passe-lui ça par courriel.",
    "Il me faut la facture de Mme Jacquet dans sa boîte mail, avec mon logo et mon IBAN. Bergère 860 € HT, TVA 20 %.",
])
async def test_une_seule_demande_deux_accords(client, monkeypatch, boite, demande):  # noqa: F811
    appels, fil, carte = await preparer(client, monkeypatch, "champ", demande)
    assert "send_email" in _noms_offerts(appels[0])
    assert "mail" in carte["arguments"]["a_savoir"]
    mail, = (await accord(client, fil, carte)).json()["confirmations"]
    assert mail["arguments"]["to"] == ADRESSE
    boite.send_message.assert_not_called()
    assert "envoyé" in (await accord(client, fil, mail)).json()["result"]
    boite.send_message.assert_awaited_once()


@pytest.mark.parametrize("refus", ["brouillon", "mail", "compte"])
async def test_un_refus_ne_numerote_et_n_envoie_rien(client, monkeypatch, boite, refus):  # noqa: F811
    _, fil, carte = await preparer(client, monkeypatch, "ensemble")
    reponse = (await accord(client, fil, carte, refus != "brouillon")).json()
    if refus == "brouillon":
        assert reponse["status"] == "cancelled" and not reponse.get("confirmations")
    else:
        mail, = reponse["confirmations"]
        if refus == "compte":
            async with get_session_context() as session:
                (await session.get(EmailAccount, "atelier")).email = "autre@exemple.test"
        resultat = (await accord(client, fil, mail, refus == "compte")).json()
        if refus == "compte":
            assert "Aucun mail envoyé" in resultat["result"]
        else:
            assert resultat["status"] == "cancelled"
    async with get_session_context() as session:
        pieces = (await session.execute(select(Invoice))).scalars().all()
        assert [p.status for p in pieces] == ([] if refus == "brouillon" else ["draft"])
        assert all(invoices._numero_provisoire(p.invoice_number) for p in pieces)
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("adresse,mail,motif", [
    (None, MAIL, "adresse"),
    (ADRESSE, {**MAIL, "to": "intrus@exemple.test"}, "envoyer le PDF"),
    (ADRESSE, {**MAIL, "body": "Votre facture de 860 € TTC."}, "montant"),
    (ADRESSE, {**MAIL, "_pdf_confirme": "faux"}, "mail"),
])
async def test_si_le_mail_est_impossible_le_brouillon_reste(client, monkeypatch, boite, adresse, mail, motif):  # noqa: F811
    _, fil, carte = await preparer(client, monkeypatch, "successifs", adresse=adresse, mail=mail)
    reponse = (await accord(client, fil, carte)).json()
    assert "Aucun mail préparé" in reponse["result"] and motif in reponse["result"]
    assert not reponse.get("confirmations")
    async with get_session_context() as session:
        assert (await session.execute(select(Invoice))).scalars().one().status == "draft"
    boite.send_message.assert_not_called()


async def test_devis_avec_logo_sans_iban(client, monkeypatch, boite):  # noqa: F811
    appels, fil, carte = await preparer(client, monkeypatch, "champ", DEMANDE.replace("la facture", "le devis"), piece="devis")
    assert "Aucun IBAN sur un devis" in appels[-1]["messages"][-1]["content"]
    mail, = (await accord(client, fil, carte)).json()["confirmations"]
    page = PdfReader(BytesIO((await client.get(url(fil, mail))).content)).pages[0]
    assert len(page.images) == 1 and PAPIER not in " ".join(page.extract_text().split())
    boite.send_message.assert_not_called()


async def test_ne_rien_promettre_en_l_absence_de_logo_et_de_compte(client, monkeypatch, boite):  # noqa: F811
    appels, _, carte = await preparer(client, monkeypatch, "seul", profil=False)
    consigne = appels[-1]["messages"][-1]["content"]
    assert "Aucun logo" in consigne and "Aucun IBAN" in consigne
    assert "imprimé" not in str(carte)


def reprendre(client, monkeypatch, fil):
    envoyer = client.post

    async def dans_le_fil(chemin, **options):
        if chemin == "/api/chat/send":
            options["json"]["conversation_id"] = fil
        return await envoyer(chemin, **options)

    monkeypatch.setattr(client, "post", dans_le_fil)


@pytest.mark.parametrize("suite", [
    "Parfait, elle l'attend par mail",
    "Envoie-la à Odette.",
    "Fais-lui suivre la facture du dérailleur.",
    "Mme Fiquet souhaite la recevoir dans sa boîte mail.",
])
async def test_le_mail_demande_ensuite_joint_la_bonne_facture(client, monkeypatch, boite, suite):  # noqa: F811
    _, fil, carte = await preparer(client, monkeypatch, "seul", DERAILLEUR, adresse=VELO, ancienne=True)
    assert not (await accord(client, fil, carte)).json().get("confirmations")
    reprendre(client, monkeypatch, fil)
    mail = {**MAIL, "subject": "Votre dérailleur", "body": "Votre facture de 54 € TTC est jointe."}
    appels, cartes, _ = await _jouer(client, monkeypatch, suite, [
        outils(("send_email", mail)), flux_texte("Vérifie le mail et le PDF.")])
    assert "send_email" in _noms_offerts(appels[0])
    assert set(cartes) == {"send_email"}
    proposition = cartes["send_email"]["confirmation"]
    contenu = (await client.get(url(fil, proposition))).content
    page = PdfReader(BytesIO(contenu)).pages[0]
    texte = " ".join(page.extract_text().split())
    assert PAPIER in texte and "54,00" in texte and "dérailleur" in texte and len(page.images) == 1
    boite.send_message.assert_not_called()
    assert "envoyé" in (await accord(client, fil, proposition)).json()["result"]
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert envoi.to == [VELO] and envoi.attachments[0][1] == contenu


async def test_une_facture_payee_de_la_meme_cliente_ne_remplace_pas_le_brouillon(client, monkeypatch, boite):  # noqa: F811
    _, fil, carte = await preparer(client, monkeypatch, "ensemble", ancienne=True)
    mail, = (await accord(client, fil, carte)).json()["confirmations"]
    assert mail["arguments"]["to"] == ADRESSE
    assert "1 032,00" in " ".join(mail["arguments"]["_piece_ecran"]["montant"].split())
    assert "envoyé" in (await accord(client, fil, mail)).json()["result"]
    async with get_session_context() as session:
        pieces = (await session.execute(select(Invoice))).scalars().all()
        assert {p.total_ttc: p.status for p in pieces} == {954.8: "paid", 1032: "sent"}
    boite.send_message.assert_awaited_once()


async def test_une_creation_refusee_ne_reprend_pas_une_autre_facture_du_fil(client, monkeypatch, boite):  # noqa: F811
    _, fil, carte = await preparer(client, monkeypatch, "seul")
    assert not (await accord(client, fil, carte)).json().get("confirmations")
    reprendre(client, monkeypatch, fil)
    sans_client = {"contact_id": "fiche-introuvable", "document_type": "facture", "lines": [LIGNE]}
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        outils(("create_invoice", sans_client), ("send_email", MAIL)), flux_texte("Vérifie le client.")])
    assert "send_email" not in cartes
    assert not (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("incident", ["autre_tour", "compte_illisible", "creation_refusee", "pdf_indisponible"])
async def test_le_premier_accord_ne_suffit_jamais_a_envoyer(client, monkeypatch, boite, incident):  # noqa: F811
    if incident == "compte_illisible":
        monkeypatch.setattr(workspace_tools, "get_email_confirmation_destination", AsyncMock(side_effect=RuntimeError))
    _, fil, carte = await preparer(client, monkeypatch, "champ")
    if incident == "autre_tour":
        tool_confirmations.nouveau_tour(fil)
    if incident == "creation_refusee":
        monkeypatch.setattr(invoices, "create_invoice", AsyncMock(side_effect=HTTPException(409, "Client modifié.")))
    if incident == "pdf_indisponible":
        monkeypatch.setattr(invoices, "_get_invoice_output_dir", AsyncMock(side_effect=OSError))
    reponse = await accord(client, fil, carte)
    assert reponse.status_code == 200 and not reponse.json().get("confirmations")
    assert not (await client.get(f"/api/chat/conversations/{fil}/confirmations")).json()["confirmations"]
    if incident != "creation_refusee":
        assert "Aucun mail préparé" in reponse.json()["result"]
    async with get_session_context() as session:
        pieces = (await session.execute(select(Invoice))).scalars().all()
        assert [p.status for p in pieces] == ([] if incident == "creation_refusee" else ["draft"])
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("texte", ["Par virement.", "À régler par virement.", "Merci de régler par virement."])
async def test_un_premier_envoi_ne_reclame_pas_la_facture_precedente(client, monkeypatch, boite, texte):  # noqa: F811
    _, fil, carte = await preparer(client, monkeypatch, "ensemble", ancienne=True,
                                  mail={**MAIL, "body": MAIL["body"] + " " + texte})
    reponse = (await accord(client, fil, carte)).json()
    assert reponse.get("confirmations"), reponse["result"]
    mail, = reponse["confirmations"]
    assert mail["arguments"]["to"] == ADRESSE and mail["arguments"]["_piece_ecran"]["emission"] is True
    assert "1 032,00" in " ".join(mail["arguments"]["_piece_ecran"]["montant"].split())
    boite.send_message.assert_not_called()
    assert "envoyé" in (await accord(client, fil, mail)).json()["result"]
    boite.send_message.assert_awaited_once()


@pytest.mark.parametrize("texte", [
    "À régler par virement, 954,80 €.",
    "Prévoyez 860 euros pour cette facture.",
    "Montant de la facture 1 032 CHF.",
    "Merci de régler <b>954,80</b>&nbsp;€.",
    "Votre facture de 1 032 € HT.",
])
async def test_un_montant_faux_meme_sans_indication_ttc_empeche_le_mail(client, monkeypatch, boite, texte):  # noqa: F811
    _, fil, carte = await preparer(client, monkeypatch, "ensemble",
                                  mail={**MAIL, "body": texte, "is_html": "<b>" in texte})
    reponse = (await accord(client, fil, carte)).json()
    assert not reponse.get("confirmations") and "montant" in reponse["result"].lower()
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("texte", [
    "Votre facture de 1 032 € vous parvient avec ce message, le compte figure sur la pièce.",
    "Pour la bergère, 860 € HT et 172 € de TVA. Merci de régler 1 032 euros par virement.",
    "Vous pouvez verser les 1 032 EUR sur notre compte.",
    "À payer à réception, 1 032,00 € TTC.",
    "Montant à verser, 1 032 € TVA incluse.",
    "La bergère revient à 860 € H.T., soit 1 032 € toutes taxes comprises.",
])
async def test_le_mail_de_la_nouvelle_piece_garde_les_montants_justes(client, monkeypatch, boite, texte):  # noqa: F811
    _, fil, carte = await preparer(client, monkeypatch, "successifs", ancienne=True, mail={**MAIL, "body": texte})
    mail, = (await accord(client, fil, carte)).json()["confirmations"]
    assert mail["arguments"]["body"] == texte
    assert "1 032,00" in " ".join(mail["arguments"]["_piece_ecran"]["montant"].split())
    boite.send_message.assert_not_called()
