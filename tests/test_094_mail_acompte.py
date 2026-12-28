"""j-factures-014. Le devis cité peut être l'origine d'une facture d'acompte."""

from io import BytesIO

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact
from app.models.schemas import CreateInvoiceRequest
from app.routers import invoices
from pypdf import PdfReader

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger
from tests.test_094_pdf_au_mail import accord, boite, emettre, lire, url  # noqa: F401
from tests.test_094_solde_devis import creer

M9 = "Envoie à Côme la facture d'acompte du devis {devis}"
MAIL = {"to": "client", "subject": "Votre facture d'acompte", "body": "Bonjour Côme, voici la facture d'acompte."}
ADRESSE = "come@agence-pervenche.test"
LIGNE = {"description": "Banquette", "quantity": 1, "unit_price_ht": 2750, "tva_rate": 20}


async def pieces(client, *, brouillon=False):
    (contact,) = await ranger(Contact(first_name="Côme", last_name="Sangouard", address="9 rue du Pont", email=ADRESSE))
    async with get_session_context() as session:
        devis, autre = [await invoices.create_invoice(CreateInvoiceRequest(
            document_type="devis", contact_id=contact, lines=[LIGNE]), session) for _ in range(2)]
    avance = await creer(client, devis, [dict(LIGNE, description=f"Acompte sur {devis.invoice_number}", unit_price_ht=1100)])
    return devis, autre, avance if brouillon else await emettre(avance)


@pytest.mark.parametrize("demande", [
    M9,
    "Côme attend par mail l’avance sur le devis {devis}.",
    "Il faut transmettre à Côme la {facture} qui va avec {devis}.",
    "Sur le dossier {devis}, fais parvenir la facture de l’acompte à Côme par courriel.",
])
async def test_seule_la_facture_liee_part_avec_son_numero(client, boite, monkeypatch, demande):  # noqa: F811
    devis, _, avance = await pieces(client)
    phrase = demande.format(devis=devis.invoice_number, facture=avance.invoice_number)
    mail = dict(MAIL, piece_facturation=avance.invoice_number)
    _, cartes, _ = await _jouer(client, monkeypatch, phrase, [
        outils(("send_email", mail)), flux_texte("Vérifie l’envoi.")])
    assert set(cartes) == {"send_email"}
    fil, carte = cartes["send_email"]["conversation_id"], cartes["send_email"]["confirmation"]
    affichage = carte["arguments"]
    assert affichage["to"] == ADRESSE
    assert affichage["_piece_ecran"]["nom"] == avance.invoice_number + ".pdf"
    assert affichage["_piece_ecran"]["emission"] is False
    contenu = (await client.get(url(fil, carte))).content
    texte = " ".join(PdfReader(BytesIO(contenu)).pages[0].extract_text().split())
    assert all(v in texte for v in (avance.invoice_number, devis.invoice_number, "1 320,00"))
    boite.send_message.assert_not_called()
    assert "envoyé" in (await accord(client, fil, carte)).json()["result"]
    boite.send_message.assert_awaited_once()
    envoi = boite.send_message.await_args.args[0]
    assert envoi.to == [ADRESSE] and envoi.attachments == [(avance.invoice_number + ".pdf", contenu, "application/pdf")]
    assert (await lire(devis.id)).status == "draft"


@pytest.mark.parametrize("erreur", ["autre", "deux", "facture", "corps", "destinataire"])
async def test_le_numero_cite_doit_etre_celui_de_la_piece_ou_de_son_devis(client, boite, monkeypatch, erreur):  # noqa: F811
    devis, autre, avance = await pieces(client, brouillon=True)
    ref = autre.invoice_number if erreur == "autre" else devis.invoice_number
    demande = M9.format(devis=ref)
    mail = dict(MAIL, piece_facturation=avance.invoice_number)
    if erreur == "deux":
        demande += " et du " + autre.invoice_number
    elif erreur == "facture":
        demande += ", la FACT-2025-099"
    elif erreur == "corps":
        mail["body"] += " Pour le devis " + autre.invoice_number
    elif erreur == "destinataire":
        mail["to"] = "autre@exemple.test"
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils(("send_email", mail)), flux_texte("Vérifie la pièce.")])
    assert not cartes
    assert (await lire(avance.id)).status == "draft"
    boite.send_message.assert_not_called()


async def test_le_mail_peut_preciser_le_devis_et_le_lien_est_relu_au_clic(client, boite, monkeypatch):  # noqa: F811
    from app.models.entities import Invoice

    devis, autre, avance = await pieces(client)
    mail = dict(MAIL, piece_facturation=avance.invoice_number,
                body=f"Bonjour, voici la facture {avance.invoice_number} pour votre devis {devis.invoice_number}.")
    _, cartes, _ = await _jouer(client, monkeypatch, M9.format(devis=devis.invoice_number), [
        outils(("send_email", mail)), flux_texte("Vérifie l’envoi.")])
    fil, carte = cartes["send_email"]["conversation_id"], cartes["send_email"]["confirmation"]
    async with get_session_context() as session:
        # Simuler un lien devenu incohérent après présentation de la carte.
        (await session.get(Invoice, avance.id)).acompte_sur_id = autre.id
        await session.commit()
    assert (await client.get(url(fil, carte))).status_code != 200
    refus = (await accord(client, fil, carte)).json()["result"]
    assert "changé" in refus and "Aucun mail envoyé." in refus
    boite.send_message.assert_not_called()
