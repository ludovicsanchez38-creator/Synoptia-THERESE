"""Retirer une adresse du carnet doit aussi interrompre une carte préparée avec cette adresse."""

import pytest
from app.models.database import get_session_context
from app.models.entities import Invoice

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_paiements import carte_relance, emettre, verser
from tests.test_094_pdf_au_mail import (  # noqa: F401
    CLIENT,
    MESSAGE,
    accord,
    boite,
    creer,
    lire,
    proposer,
)


async def retirer(client, piece):
    fiche = await client.patch(f"/api/memory/contacts/{piece.contact_id}", json={"email": None})
    assert fiche.status_code == 200 and not fiche.json()["email"]


@pytest.mark.parametrize("cas", ["brouillon", "copie", "relance", "relance et pièce"])
async def test_retirer_l_adresse_avant_l_accord(client, boite, monkeypatch, cas):  # noqa: F811
    piece = await creer() if cas == "brouillon" else await emettre(echue=True)
    if cas.startswith("relance"):
        assert (await verser(client, piece, 120.35)).status_code == 200
        vue = await carte_relance(client, monkeypatch, piece, "339,65", joindre=cas == "relance et pièce")
        fil, carte = vue["conversation_id"], vue["confirmation"]
    else:
        fil, carte = await proposer(client, monkeypatch, piece)
    assert carte["arguments"]["to"] == CLIENT
    await retirer(client, piece)
    reponse = (await accord(client, fil, carte)).json()["result"]
    assert "Aucun mail envoyé" in reponse and "adresse" in reponse
    boite.send_message.assert_not_called()
    apres = await lire(piece.id)
    assert apres.invoice_number == piece.invoice_number
    assert apres.total_ttc == 460
    if cas == "brouillon":
        assert apres.status == "draft" and apres.reste_du is None
    else:
        assert apres.reste_du == (339.65 if cas.startswith("relance") else 460)


async def test_relance_sans_numero_apres_un_changement_d_adresse(client, boite, monkeypatch):  # noqa: F811
    piece = await emettre(echue=True)
    nouvelle = "bureau@exemple.test"
    fiche = await client.patch(f"/api/memory/contacts/{piece.contact_id}", json={"email": nouvelle})
    assert fiche.json()["email"] == nouvelle and (await lire(piece.id)).total_ttc == 460
    assert not await carte_relance(client, monkeypatch, piece, "460", reference=False)
    mail = {"to": nouvelle, "subject": "Rappel de paiement", "body": "Bonjour, il reste 460 € TTC à régler."}
    _, cartes, _ = await _jouer(client, monkeypatch, "Relance Zoé pour sa facture.", [
        outils(("send_email", mail)), flux_texte("Vérifie le rappel.")])
    assert cartes["send_email"]["confirmation"]["arguments"]["to"] == nouvelle
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("cas", ["copie", "relance", "sans numéro"])
async def test_la_piece_garde_son_historique_sans_redonner_l_adresse_au_mail(client, boite, monkeypatch, cas):  # noqa: F811
    piece = await emettre(echue=True)
    await retirer(client, piece)
    async with get_session_context() as session:
        assert (await session.get(Invoice, piece.id)).client_email == CLIENT
    if cas != "copie":
        assert not await carte_relance(client, monkeypatch, piece, "460", reference=cas == "relance")
    else:
        mail = {**MESSAGE, "piece_facturation": piece.invoice_number}
        _, cartes, _ = await _jouer(client, monkeypatch, "Renvoie la facture à Zoé.", [
            outils(("send_email", mail)), flux_texte("Indique son adresse.")])
        assert not cartes
    boite.send_message.assert_not_called()
