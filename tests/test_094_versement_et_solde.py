"""j-factures-015. Le montant encaissé peut être accompagné d'un total ou du reste."""

from datetime import date, timedelta

import pytest
from app.services import changements, changements_paiements

from tests.test_092_relance_annoncee_sans_outil import _jouer, _noms_offerts, flux_texte
from tests.test_093_changer_depuis_la_conversation import OUTIL, outils
from tests.test_094_corriger_brouillon import brouillon, lire, pdf
from tests.test_094_paiements import paiement
from tests.test_094_pdf_au_mail import accord, boite, emettre  # noqa: F401

HIER = date.today() - timedelta(days=1)
M8 = "Hélène m'a versé 600 € hier, elle doit me payer le reste en janvier"
V13 = "Le camping m'a versé 400 €, le reste arrivera demain"


@pytest.mark.parametrize("demande", [
    M8,
    "Hélène Dubief m'a fait un virement de 600 € hier pour ses rideaux d'octobre. Note-le, et dis-moi ce qu'elle me doit encore",
    "Sur le compte hier, six cents euros d'Hélène. Elle me doit toujours neuf cent quarante-huit euros.",
    "Hélène a soldé une partie hier, 600 euros. Demain on verra pour la suite.",
    "Sur 1 548 €, inscris le premier virement d’Hélène effectué hier, de 600 €.",
    "Hélène n'a pas tout réglé, mais j'ai reçu 600 € hier",
    "Note les 600 € reçus hier d'Hélène, l'impayé des rideaux",
    "Hélène m'a fait un virement de 600 € hier, sur les 1 548 €",
    V13,
    "Du camping, quatre cents euros de reçus aujourd’hui. Le solde est prévu demain.",
    "Le camping devait 1 008 euros. Encaissement du jour, 400 euros, il reste 608 euros.",
    "Ça y est pour les 400 € du camping. Les 608 € ne sont pas encore arrivés.",
    "Thierry m'a réglé 400 € sur les 1 008 € de sa facture d'octobre",
    "J'ai enfin touché 400 € sur l'impayé du camping",
    "j'ai reçu quatre cents euros du camping pour la facture d'octobre",
    "Le camping vient de payer 400 €, il n'a pas tout réglé",
    "400 € du camping ce matin, il doit encore me payer 608 €",
])
async def test_un_versement_sur_une_facture_emise(client, boite, monkeypatch, demande):  # noqa: F811
    helene = "Hélène" in demande
    nom, prix, montant, solde, jour = ("Dubief", 1290, 600, 948, HIER) if helene else (
        "Malandain", 840, 400, 608, date.today())
    facture = await emettre(await brouillon(quoi="facture", nom=nom, lignes=[
        dict(quantity=1, description="Rideaux" if helene else "Location", unit_price_ht=prix, tva_rate=20)]))
    args = paiement(facture, montant=montant, date=jour.isoformat())
    appels, cartes, _ = await _jouer(client, monkeypatch, demande, [
        outils((OUTIL, args)), flux_texte("Vérifie le versement.")])
    assert {"search_invoices", OUTIL} <= _noms_offerts(appels[0])
    assert set(cartes) == {OUTIL}
    proposition = cartes[OUTIL]["confirmation"]
    affichage = proposition["arguments"]
    assert facture.invoice_number in affichage["element"] and nom in affichage["element"]
    assert f"{jour:%d/%m/%Y}" in affichage["apres"] and f"{montant},00" in affichage["apres"]
    assert f"{solde},00" in affichage["apres"]
    assert (await lire(facture.id)).status == "sent"
    assert (await accord(client, cartes[OUTIL]["conversation_id"], proposition)).status_code == 200
    piece = await lire(facture.id)
    assert (piece.montant_regle, piece.reste_du, piece.status) == (montant, solde, "partial")
    assert len(piece.versements) == 1 and piece.versements[0].date == jour.isoformat()
    assert f"{solde},00" in await pdf(facture.id)
    boite.send_message.assert_not_called()


@pytest.mark.parametrize("phrase,montant", [
    ("J’ai reçu quatre cents euros", 100), ("J’ai reçu mille quatre cents euros", 400),
    ("J’ai reçu quatre cent cinq euros", 400), ("Elle a versé 400 CHF sur les 600 €", 500),
    ("Le camping m'a payé 400 €, il reste 608 €", 1008), ("Hélène a réglé 600 € hier", 600),
])
def test_un_nombre_ou_une_date_inventes_restent_refuses(phrase, montant):
    with pytest.raises(changements.Refus):
        changements_paiements.verifier_demande({"montant": montant, "cible": "FACT-2026-001"}, phrase)


def test_meme_le_choix_restreint_propose_les_outils_en_presence_d_un_montant():
    from types import SimpleNamespace

    from app.services.tool_selection import domaines_demandes

    for demande in (V13, "Hier, six cents euros de la part de ma cliente. Demain le reliquat."):
        groupes = domaines_demandes([SimpleNamespace(role="user", content=demande)])
        assert {"factures", "changement"} <= groupes


@pytest.mark.parametrize("texte,montant", [
    ("quatre cents euros", 400),
    ("six cent un euros", 601),
    ("mille cinq cent quarante-huit euros", 1548),
    ("deux mille trois cents euros", 2300),
    ("quatre-vingts euros et trente-cinq centimes", 80.35),
    ("trois cent vingt euros cinquante", 320.50),
    ("cent euros et un centime", 100.01),
    ("quatre cents euros et dix", 400.10),
    ("cent quatre-vingt-dix euros", 190),
    ("deux cent quatre-vingt-un euros", 281),
])
def test_une_somme_en_toutes_lettres_se_compare_au_centime(texte, montant):
    for valeur in (montant, montant + 1):
        arguments = {"montant": valeur, "cible": "FACT-2026-001"}
        if valeur == montant:
            changements_paiements.verifier_demande(arguments, "On vient de me verser " + texte)
            assert arguments["_devise_dite"] == "EUR"
        else:
            with pytest.raises(changements.Refus):
                changements_paiements.verifier_demande(arguments, "On vient de me verser " + texte)


@pytest.mark.parametrize("phrase,montant", [
    ("Quatre cents euros et 10 € pour la facture", 400.10),
    ("Quatre cents euros et dix euros pour la facture", 400.10),
    ("Ils ont versé 400 € et promis 610 € de plus", 400),
    ("Règlement de 400 dollars sur les 1 008 € de la facture", 1008),
    ("Reçu 400 € le 12 janvier et 350 € le 16 février", 400),
    ("Quatre cents euros, puis 10 €, pour la facture", 10),
    ("Elle vient de régler 400,50 €, sur un total de 1 008 CHF", 400.50),
])
async def test_deux_versements_ou_une_seconde_somme_incoherente(client, monkeypatch, phrase, montant):
    facture = await emettre(await brouillon(quoi="facture", lignes=[
        dict(quantity=1, description="Location", unit_price_ht=840, tva_rate=20)]))
    _, cartes, _ = await _jouer(client, monkeypatch, phrase, [
        outils((OUTIL, paiement(facture, montant=montant))), flux_texte("Vérifie la somme.")])
    assert not cartes
    assert (await lire(facture.id)).status == "sent"


async def test_le_solde_annonce_sans_chiffres_peut_etre_confirme(client, monkeypatch):
    facture = await emettre(await brouillon(quoi="facture"))
    _, cartes, _ = await _jouer(client, monkeypatch, "L’impayé est soldé, elle a entièrement réglé.", [
        outils((OUTIL, paiement(facture, reglement_integral=True))), flux_texte("Vérifie le règlement.")])
    assert "460,00" in cartes[OUTIL]["confirmation"]["arguments"]["apres"]
    assert (await lire(facture.id)).status == "sent"


async def test_le_montant_integral_ne_peut_pas_etre_partiel(client, monkeypatch):
    facture = await emettre(await brouillon(quoi="facture"))
    _, cartes, _ = await _jouer(client, monkeypatch, "Reçu 100 € de Zoé", [
        outils((OUTIL, paiement(facture, reglement_integral=True, montant=100))), flux_texte("Vérifie le montant.")])
    assert not cartes
    assert (await lire(facture.id)).status == "sent"


@pytest.mark.parametrize("texte,montant", [
    ("400 euros et vingt centimes", 400.20),
    ("1 008 euros cinquante", 1008.50),
    ("400 € et 20 centimes", 400.20),
    ("400 euros et 20 euros", 400.20),
])
def test_euros_en_chiffres_et_centimes(texte, montant):
    if texte.endswith("20 euros"):
        with pytest.raises(changements.Refus):
            changements_paiements.verifier_demande({"montant": montant}, texte)
        return
    changements_paiements.verifier_demande({"montant": montant}, texte)
    with pytest.raises(changements.Refus):
        changements_paiements.verifier_demande({"montant": int(montant)}, texte)


@pytest.mark.parametrize("phrase,montant", [
    ("Sur la facture de 1 008 €, ils viennent de verser 400.", 400),
    ("Reçu 504 € du camping. Les autres 504 € arriveront plus tard.", 504),
    ("Le camping m’a viré 400 €, le reste arrivera demain.", 400),
])
async def test_verifier_uniquement_ce_qui_est_deja_arrive(client, monkeypatch, phrase, montant):
    facture = await emettre(await brouillon(quoi="facture", lignes=[
        dict(quantity=1, description="Location", unit_price_ht=840, tva_rate=20)]))
    _, cartes, _ = await _jouer(client, monkeypatch, phrase, [
        outils((OUTIL, paiement(facture, montant=montant))), flux_texte("Vérifie le versement reçu.")])
    args = cartes[OUTIL]["confirmation"]["arguments"]
    assert f"{montant},00" in args["apres"] and f"{1008-montant},00" in args["apres"]
    assert "bien été reçue" in args["a_savoir"]
    assert (await lire(facture.id)).status == "sent"
