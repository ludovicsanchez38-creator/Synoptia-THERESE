"""0.93 (chasse) : une remise, un acompte à déduire et un prix TTC dans un devis demandé en une phrase.

« Avec une remise de 10 % sur le tout » : le modèle écrivait une ligne à prix négatif, le module la refusait
en silence et la personne ne voyait que la fiche client, jamais le devis annoncé. Données inventées.
"""

import re

import pytest
from app.models.schemas import InvoiceLineRequest
from app.routers.invoices import _calculate_invoice_totals, _montants_de_ligne
from app.services import brouillon_facture, outils_metier

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_093_devis_du_nouveau_client import FICHE, _confirmer, _outils


def _ligne(description, quantite, prix, taux):
    return {"description": description, "quantity": quantite, "unit_price_ht": prix, "tva_rate": taux}


BORNE, CABLE = _ligne("Pose d'une borne", 1, 1290, 5.5), _ligne("Tirage de câble", 1, 380, 20)
SPOTS, POSE = _ligne("Projecteurs LED", 12, 85, 20), _ligne("Main d'œuvre", 2, 420, 20)


def _totaux(lignes):
    class Ligne:
        def __init__(self, brute):
            self.total_ht, self.total_ttc = _montants_de_ligne(InvoiceLineRequest(**brute))
    return _calculate_invoice_totals([Ligne(brute) for brute in lignes])


@pytest.mark.parametrize(("lignes", "ht", "ttc", "prix"), [
    pytest.param([BORNE, CABLE, _ligne("Remise 10 % sur le tout", 1, -167, 20)], 1503.0, 1635.26, [1161, 342], id="un-pourcentage-deux-taux"),
    pytest.param([BORNE, CABLE, _ligne("Remise 10 %", 1, -129, 5.5), _ligne("Remise 10 %", 1, -38, 20)], 1503.0, 1635.26, [1161, 342], id="une-ligne-par-taux"),
    pytest.param([SPOTS, POSE, _ligne("Remise commerciale", 1, -100, 20)], 1760.0, 2112.0, None, id="un-montant"),
    pytest.param([SPOTS, POSE, _ligne("Remise 10 % sur les projecteurs", 1, -102, 20)], 1758.0, 2109.6, [76.5, 420], id="une-seule-prestation"),
    pytest.param([SPOTS, POSE, _ligne("Geste commercial", -1, 100, 20)], 1760.0, 2112.0, None, id="quantite-negative"),
    pytest.param([SPOTS, POSE, _ligne("Acompte déjà facturé FACT-2026-004", 1, -558, 20)], 1302.0, 1562.4, None, id="acompte-deduit"),
])
def test_une_remise_se_repartit_au_centime(lignes, ht, ttc, prix):
    prets, refus = brouillon_facture.preparer({"document_type": "devis", "lines": lignes})
    assert refus is None
    assert all(ligne["unit_price_ht"] >= 0 and ligne["quantity"] > 0 for ligne in prets["lines"])
    obtenu = _totaux(prets["lines"])
    assert (obtenu[0], obtenu[2]) == (ht, ttc)
    if prix:
        assert [ligne["unit_price_ht"] for ligne in prets["lines"]] == prix
    touchees = [ligne["description"] for ligne in prets["lines"] if "HT, " in ligne["description"]]
    assert touchees and all(re.search(r"HT, (?:remise|geste|acompte)[^:]* : -", d) for d in touchees), "la réduction se lit sur la pièce"


@pytest.mark.parametrize(("ttc", "quantite", "taux", "attendu"), [
    (100, 3, 20, 300.0), (45, 1, 20, 45.0), (9.99, 1, 20, 9.99), (99.99, 1, 20, 99.99), ("1 200,00 €", 1, 10, 1200.0), (19.90, 7, 5.5, 139.3), (250, 2, 20, 500.0),
])
def test_un_prix_ttc_retombe_sur_son_montant(ttc, quantite, taux, attendu):
    prets, refus = brouillon_facture.preparer({"document_type": "facture", "lines": [
        {"description": "Spot", "quantity": quantite, "unit_price_ttc": ttc, "tva_rate": taux}]})
    assert refus is None and "unit_price_ttc" not in prets["lines"][0]
    assert prets["lines"][0]["quantity"] == quantite
    assert _totaux(prets["lines"])[2] == attendu


@pytest.mark.parametrize(("arguments", "dit"), [
    ({"lines": [POSE, _ligne("Remise", 1, -2000, 20)]}, "dépasse ce qu’il y a à facturer"),
    ({"lines": [_ligne("Trop-perçu", 1, -100, 20)]}, "avoir"),
    ({"lines": [POSE, _ligne("Escompte de 3 % pour paiement comptant", 1, -25.2, 20)]}, "dans notes"),
    ({"lines": [{"description": "Pose", "quantity": 1, "tva_rate": 20}]}, "Demande-le"),
    ({"lines": [{**POSE, "quantity": 0}]}, "quantité"),
    ({"lines": [POSE], "remise_pourcent": 10}, "ligne de plus"),
    ({"lines": [{**POSE, "discount": 10}]}, "ligne de plus"),
    ({"lines": [{**POSE, "unit_price_ttc": 420.5}]}, "ne correspondent pas"),
    ({"lines": "une pose"}, "liste"),
])
def test_ce_qui_reste_impossible_s_explique_au_modele(arguments, dit):
    _, refus = brouillon_facture.preparer({"document_type": "devis", **arguments})
    assert refus is not None and dit in refus


def test_en_franchise_un_prix_ttc_reste_le_prix(monkeypatch):
    class Profil:
        def sans_tva(self):
            return True
    monkeypatch.setattr("app.services.user_profile.get_cached_profile", lambda: Profil())
    prets, refus = brouillon_facture.preparer({"document_type": "devis", "lines": [
        {"description": "Séance", "quantity": 2, "unit_price_ttc": 60, "tva_rate": 20}]})
    assert refus is None and prets["tva_applicable"] is False
    assert prets["lines"][0] == {"description": "Séance", "quantity": 2, "unit_price_ht": 60, "tva_rate": 0}


DEMANDE = "Devis pour Mme Rolland, 8 rue de la Mairie à Peipin : 12 projecteurs à 85 € HT, 2 jours de pose à 420 €, TVA 20 %, remise de 100 € sur le total."
REMISE = {"document_type": "devis", "lier_au_contact_en_attente": True, "lines": [SPOTS, POSE, _ligne("Remise", 1, -100, 20)]}
IMPOSSIBLE = {**REMISE, "lines": [SPOTS, POSE], "remise_montant": 100}


@pytest.mark.parametrize("tours", [
    pytest.param([_outils(("create_contact", FICHE), ("create_invoice", REMISE)), flux_texte("Tout est prêt.")], id="ligne-negative"),
    pytest.param([_outils(("create_contact", FICHE), ("create_invoice", IMPOSSIBLE)), flux_texte("Je prépare le devis."),
                  _outils(("create_invoice", REMISE))], id="champ-invente-puis-corrige"),
])
async def test_le_devis_remise_du_nouveau_client_arrive(client, monkeypatch, tours):
    _, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, tours)
    assert "Le devis te sera proposé juste après ton accord" in texte
    fil = cartes["create_contact"]["conversation_id"]
    suite, = (await _confirmer(client, cartes["create_contact"]["confirmation"], fil))["confirmations"]
    await _confirmer(client, suite, fil)
    devis, = (await client.get("/api/invoices/")).json()
    assert (devis["subtotal_ht"], devis["total_ttc"]) == (1760.0, 2112.0)


async def test_un_devis_impossible_se_dit(client, monkeypatch):
    """Le modèle s'entête : la personne lit que le devis n'est pas préparé, au lieu d'attendre."""
    _, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, [
        _outils(("create_contact", FICHE), ("create_invoice", IMPOSSIBLE)), flux_texte("Je prépare le devis."), flux_texte("C’est noté.")])
    assert set(cartes) == {"create_contact"} and "n’est pas encore préparé" in texte


async def test_le_client_deja_connu_n_a_pas_de_carte_vouee_a_l_echec(client, monkeypatch):
    contact = (await client.post("/api/memory/contacts", json=FICHE)).json()
    _, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [
        _outils(("create_invoice", {**IMPOSSIBLE, "contact_id": contact["id"], "lier_au_contact_en_attente": False})),
        _outils(("create_invoice", {**REMISE, "contact_id": contact["id"], "lier_au_contact_en_attente": False})), flux_texte("Prêt.")])
    carte = cartes["create_invoice"]
    await _confirmer(client, carte["confirmation"], carte["conversation_id"])
    devis, = (await client.get("/api/invoices/")).json()
    assert devis["total_ttc"] == 2112.0


def test_l_outil_dit_comment_ecrire_une_remise():
    outil = next(o for o in outils_metier.OUTILS_METIER if o["function"]["name"] == "create_invoice")
    lignes = outil["function"]["parameters"]["properties"]["lines"]
    assert "prix négatif" in lignes["description"] and "unit_price_ttc" in lignes["items"]["properties"]


@pytest.mark.parametrize(("note", "jours"), [
    ("Payable à réception.", 0), ("Paiement comptant", 0), ("Paiement à la réception de la facture", 0), ("Payable à 45 jours.", 45), ("Règlement sous 15 jours", 15),
    ("Paiement 30 jours fin de mois", None), ("Travaux terminés en 12 jours", None), ("Réception des travaux le 12 janvier", None), (None, None),
])
def test_le_delai_ecrit_en_note_fixe_l_echeance(note, jours):
    from datetime import date, timedelta

    from app.services.civil_time import date_civile_paris

    prets, refus = brouillon_facture.preparer({"document_type": "facture", "notes": note, "lines": [POSE]})
    assert refus is None
    assert prets.get("due_date") == (None if jours is None else (date_civile_paris() + timedelta(days=jours)).isoformat())
    donnee, _ = brouillon_facture.preparer({"document_type": "facture", "notes": note, "lines": [POSE], "due_date": str(date(2027, 3, 1))})
    assert donnee["due_date"] == "2027-03-01", "la date donnée l'emporte"


@pytest.mark.parametrize("client_connu", [True, False])
async def test_le_modele_sait_que_la_carte_est_juste(client, monkeypatch, client_connu):
    """« La première carte est incorrecte, ne la valide pas », devant l'unique carte, qui était juste : le modèle relisait
    ses lignes transformées et croyait s'être trompé. Il relit maintenant son propre appel, et le total de la carte."""
    appels_du_modele = [("create_invoice", REMISE)]
    if client_connu:
        contact = (await client.post("/api/memory/contacts", json=FICHE)).json()
        appels_du_modele = [("create_invoice", {**REMISE, "contact_id": contact["id"], "lier_au_contact_en_attente": False})]
    else:
        appels_du_modele.insert(0, ("create_contact", FICHE))
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDE, [_outils(*appels_du_modele), flux_texte("Prêt.")])
    relu = str(appels[-1])
    assert "1760.00 HT, 2112.00 TTC" in relu and "forme voulue" in relu
    assert "-100" in relu and "-54,84" not in relu, "son appel reste celui qu'il a écrit"
    if client_connu:
        assert "-54,84" in str(cartes["create_invoice"]["confirmation"]["arguments"]["lines"]).replace("\\xa0", " ")


@pytest.mark.parametrize(("deduction", "attendu"), [
    ({"description": "Remise 5 %", "unit_price_ttc": -20.4}, 387.6), ({"description": "Remise 5 %", "unit_price_ht": -18.55}, 387.6),
    ({"description": "Remise fidélité", "unit_price_ttc": -8}, 400.0), ({"description": "Remise 10 %", "unit_price_ttc": -40.8}, 367.2),
])
def test_une_remise_sur_des_prix_ttc_tombe_au_centime(deduction, attendu):
    prets, refus = brouillon_facture.preparer({"document_type": "devis", "lines": [
        {"description": "Néons", "quantity": 6, "unit_price_ttc": 48, "tva_rate": 10}, {"description": "Pose", "quantity": 1, "unit_price_ttc": 120, "tva_rate": 10},
        {"quantity": 1, "tva_rate": 10, **deduction}]})
    assert refus is None and _totaux(prets["lines"])[2] == attendu
    assert all(set(ligne) == {"description", "quantity", "unit_price_ht", "tva_rate"} for ligne in prets["lines"])
