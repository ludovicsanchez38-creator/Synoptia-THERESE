"""j-factures-019. Le montant encaissé doit provenir de la partie reçue du message."""

import pytest

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, outils
from tests.test_094_corriger_brouillon import brouillon, lire, pdf
from tests.test_094_paiements import paiement
from tests.test_094_pdf_au_mail import accord, boite, emettre  # noqa: F401


async def _location():
    return await emettre(await brouillon(quoi="facture", lignes=[
        dict(quantity=1, description="Location", unit_price_ht=840, tva_rate=20)]))


@pytest.mark.parametrize("demande,recu,reste", [
    ("J’ai reçu 400 € du camping. Le solde de 608 € arrivera demain.", 400, 608),
    ("Les 608 € de solde viendront en janvier. J’ai reçu 400 € aujourd’hui.", 400, 608),
    ("Sur mon compte ce matin, 400,50 €. Reste à encaisser 607,50 €.", 400.50, 607.50),
])
@pytest.mark.parametrize("inverse", [True, False])
async def test_quand_le_solde_est_nomme(client, monkeypatch, boite, demande, recu, reste, inverse):  # noqa: F811
    facture = await _location()
    geste = paiement(facture, montant=reste if inverse else recu)
    _, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, geste)), flux_texte("Vérifie le versement reçu.")])
    assert (await lire(facture.id)).status == "sent"
    if inverse:
        assert not cartes
        return
    assert (await accord(client, cartes[OUTIL]["conversation_id"], cartes[OUTIL]["confirmation"])).status_code == 200
    piece = await lire(facture.id)
    assert (piece.montant_regle, piece.reste_du) == (recu, reste)
    assert f"{reste:.2f}".replace(".", ",") in await pdf(facture.id)
    boite.send_message.assert_not_called()


RECU = "Un chèque de 400 € est arrivé"
ATTENTE = "608 € suivront en janvier"


@pytest.mark.parametrize("montant,source", [
    (608, None), (400, None), (608, RECU), (400, ATTENTE), (400, "400 €"),
    (400, "Un chèque de 400 €"), (400, "Règlement de 400 €"), (400, RECU + ". " + ATTENTE),
])
async def test_deux_parts_interchangeables_sans_source_verifiable(client, monkeypatch, montant, source):
    piece = await _location()
    geste = paiement(piece, montant=montant)
    if source is not None:
        geste["extrait_versement"] = source
    _, cartes, _ = await _jouer(client, monkeypatch, RECU + ". " + ATTENTE + ".", [
        outils((OUTIL, geste)), flux_texte("Vérifie les montants.")])
    assert not cartes
    assert (await lire(piece.id)).status == "sent"


@pytest.mark.parametrize("source,autre", [
    ("Le chèque de 400 € est déposé", "On attend les 608 € à la livraison"),
    ("Quatre cents euros sont entrés", "Le complément de 608 € viendra à Noël"),
    ("Pointage de la banque : 400 € crédités", "608 € la semaine prochaine"),
])
@pytest.mark.parametrize("en_premier", [False, True])
async def test_le_modele_peut_justifier_la_part_recue_sans_reposer_la_question(
    client, monkeypatch, boite, source, autre, en_premier,  # noqa: F811
):
    facture = await _location()
    demande = ". ".join((source, autre) if en_premier else (autre, source)) + "."
    arguments = paiement(facture, montant=400)
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, arguments)), outils((OUTIL, dict(arguments, extrait_versement=source))),
        flux_texte("Vérifie le versement reçu.")])
    assert "extrait_versement" in appels[1]["messages"][-1]["content"]
    assert set(cartes) == {OUTIL}
    carte = cartes[OUTIL]["confirmation"]
    assert source in carte["arguments"]["a_savoir"]
    assert "400,00" in carte["arguments"]["apres"] and "Reste dû 608,00" in carte["arguments"]["apres"]
    assert (await lire(facture.id)).status == "sent"
    assert (await accord(client, cartes[OUTIL]["conversation_id"], carte)).status_code == 200
    piece = await lire(facture.id)
    assert (piece.montant_regle, piece.reste_du, len(piece.versements)) == (400, 608, 1)
    assert "608,00" in await pdf(facture.id)
    boite.send_message.assert_not_called()
