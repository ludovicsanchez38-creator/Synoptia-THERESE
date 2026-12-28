"""Relecture du 28/12/2026, A3. Une échéance demandée reste celle de la facture envoyée ; seul un délai se recompte à l'envoi."""
import json

import pytest
from app.models.entities import Invoice
from app.services import brouillon_facture, carte_executable

from tests.argent_094 import horloge
from tests.argent_094.gestes import (
    R,
    carte,
    client_fictif,
    creer,
    emettre,
    get_session_context,
    ligne,
    lire,
    oui,
    outil,
    pdf,
    poste,
)
from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_cartes_voisines import accord, demander


@pytest.fixture
def atelier(client, monkeypatch, tmp_path):
    """Lundi 28 décembre 2026."""
    poste(monkeypatch, tmp_path)
    return client


async def envoyer_le_5_janvier(client, piece):
    horloge.regler(2027, 1, 5)
    return (await emettre(client, piece))["due_date"][:10]


async def par_la_conversation(client, dit="Fais la facture de Zoé", **champs):
    async with get_session_context() as session:
        prets, refus = await brouillon_facture.preparer_dans_le_fil(
            {"document_type": "facture", "contact_id": await client_fictif(), "lines": [ligne()], **champs}, session, dit, None)
    assert refus is None, refus
    recu = json.loads(await outil("create_invoice", **prets))
    assert recu["success"], recu
    return await lire(client, recu["invoice_id"])


async def test_la_date_de_la_carte_est_celle_de_la_facture_envoyee(atelier):
    piece = await creer(atelier, await client_fictif())
    recu = await oui(await carte(quoi="facture", geste="modifier", cible=piece["id"], due_date="2027-01-31"))
    assert "31/01/2027" in recu["message"]
    assert await envoyer_le_5_janvier(atelier, piece) == "2027-01-31"
    papier = await pdf(atelier, piece)
    assert "Date d’échéance 31/01/2027" in papier and "Paiement au plus tard le 31/01/2027." in papier


async def test_meme_a_trente_jours_pile_la_carte_fait_foi(atelier):
    piece = await creer(atelier, await client_fictif(), due_date="2027-02-15")
    assert (await oui(await carte(quoi="facture", geste="modifier", cible=piece["id"], due_date="2027-01-27")))["success"]
    assert await envoyer_le_5_janvier(atelier, piece) == "2027-01-27"


@pytest.mark.parametrize("jour", ["2027-01-31", "2027-01-27"], ids=["trente-quatre jours", "trente jours tout rond"])
async def test_la_date_donnee_a_la_creation_reste(atelier, jour):
    """X7 : trente jours tout rond passaient pour le délai par défaut, et la date demandée glissait."""
    assert await envoyer_le_5_janvier(atelier, await par_la_conversation(atelier, due_date=jour)) == jour


@pytest.mark.parametrize("dit,jour,imprimee", [
    ("à régler pour le 20 janvier", "2027-01-20", "2027-01-20"), ("payable à 45 jours", "2027-02-11", "2027-02-19"), ("", None, "2027-02-04"),
], ids=["une date", "un délai", "rien"])
async def test_la_facture_du_solde_porte_l_echeance_demandee(atelier, dit, jour, imprimee):
    """« Fais la facture du solde, à régler pour le 20 janvier. » La date n'était ni sur la carte, ni dite."""
    fiche = await client_fictif()
    devis = await creer(atelier, fiche, "devis")
    await emettre(atelier, await creer(atelier, fiche, lignes=[ligne("Acompte", prix=300.0)], acompte_sur=devis["invoice_number"]))
    async with get_session_context() as session:
        prets, refus = await brouillon_facture.preparer_dans_le_fil(
            {"document_type": "facture", "solde_devis": devis["invoice_number"], "due_date": jour}, session,
            f"Fais la facture du solde du devis de Zoé {dit}", None)
    assert refus is None and prets.get("due_date") == jour and carte_executable.motif("create_invoice", prets) is None
    assert "échéance" in carte_executable.motif("create_invoice", {**prets, "due_date": "2026-12-01"})
    recu = json.loads(await outil("create_invoice", **prets))
    assert recu["success"], recu
    solde = await lire(atelier, recu["invoice_id"])
    assert (solde["total_ttc"], solde["due_date"][:10]) == (840, jour or "2027-01-27")
    assert await envoyer_le_5_janvier(atelier, solde) == imprimee
    papier = await pdf(atelier, solde)
    francais = "/".join(reversed(imprimee.split("-")))
    assert f"Date d’échéance {francais}" in papier, papier
    assert ("Paiement à 30 jours" in papier) == (jour is None) and (f"au plus tard le {francais}" in papier) == (jour is not None), papier


async def test_la_date_saisie_a_l_ecran_reste(atelier):
    neuve = await creer(atelier, await client_fictif(), due_date="2027-01-31")
    # Le formulaire envoie toujours une date ; il dit que la personne n'y a pas touché.
    modifiee = await creer(atelier, await client_fictif(), due_date="2027-01-27", echeance_choisie=False)
    assert modifiee["echeance_choisie"] is False
    rep = await atelier.put(f"{R}/{modifiee['id']}", json={"issue_date": "2026-12-28", "due_date": "2027-01-20"})
    assert rep.json()["echeance_choisie"] is True
    assert await envoyer_le_5_janvier(atelier, neuve) == "2027-01-31"
    assert await envoyer_le_5_janvier(atelier, modifiee) == "2027-01-20"


@pytest.mark.parametrize("champs,jours", [
    ({}, 30), ({"notes": "Payable à 45 jours"}, 45), ({"notes": "Payable à réception"}, 0),
    ({"dit": "Fais la facture de Zoé, payable à 30 jours", "due_date": "2027-01-27"}, 30),
    ({"dit": "Facture Zoé, échéance 60 jours", "due_date": "2027-02-26"}, 60),
])
async def test_un_delai_se_recompte_a_l_envoi(atelier, champs, jours):
    """Le modèle fait une date d'un délai : c'est la phrase de la personne qui dit lequel des deux elle a donné."""
    piece = await par_la_conversation(atelier, **champs)
    attendue = (horloge.VRAIE_D(2027, 1, 5) + horloge._dt.timedelta(days=jours)).isoformat()
    assert await envoyer_le_5_janvier(atelier, piece) == attendue


@pytest.mark.parametrize("sans_fiche", [False, True], ids=["cliente connue", "client sans fiche"])
@pytest.mark.parametrize("dit,envoyee", [("payable à 30 jours", "2027-02-04"), ("à régler pour le 27 janvier", "2027-01-27")])
async def test_de_la_phrase_a_l_envoi(atelier, monkeypatch, sans_fiche, dit, envoyee):
    """Le modèle écrit la même date dans les deux cas. La facture d'un client sans fiche attend l'accord sur la fiche."""
    facture = {"document_type": "facture", "due_date": "2027-01-27", "lines": [ligne()]}
    appels = [("create_contact", {"first_name": "Luc", "last_name": "Petit", "address": "3 rue Haute, 04100 Manosque"}),
              ("create_invoice", {**facture, "lier_au_contact_en_attente": True})] if sans_fiche else [
                  ("create_invoice", {**facture, "contact_id": await client_fictif()})]
    qui = "Nouveau client : Luc Petit, 3 rue Haute à Manosque. Fais-lui" if sans_fiche else "Fais à Zoé Vidal"
    fil, cartes, _, _ = await demander(atelier, monkeypatch, f"{qui} la facture de la pose, {dit}", outils(*appels))
    while cartes:
        reponse = (await accord(atelier, fil, cartes.pop(0))).json()
        assert reponse["status"] == "executed", reponse
        cartes += reponse.get("confirmations") or []
    piece, = (await atelier.get(R)).json()
    assert piece["due_date"][:10] == "2027-01-27"
    assert await envoyer_le_5_janvier(atelier, piece) == envoyee


async def test_une_date_depassee_par_l_envoi_devient_celle_de_l_envoi(atelier):
    """« À réception » donnée comme une date, ou une échéance oubliée : jamais due avant d'être envoyée."""
    piece = await par_la_conversation(atelier, due_date="2026-12-31")
    assert await envoyer_le_5_janvier(atelier, piece) == "2027-01-05"


async def test_un_brouillon_de_la_093_garde_son_comportement(atelier):
    piece = await creer(atelier, await client_fictif(), due_date="2027-01-31")
    async with get_session_context() as session:
        (await session.get(Invoice, piece["id"])).echeance_choisie = None
        await session.commit()
    # Rouvrir et enregistrer sans toucher aux dates ne lui invente pas un choix.
    rep = await atelier.put(f"{R}/{piece['id']}", json={"issue_date": "2026-12-28", "due_date": "2027-01-31", "notes": "Merci"})
    assert rep.json()["echeance_choisie"] is None
    assert await envoyer_le_5_janvier(atelier, piece) == "2027-02-08"


async def test_facture_tiree_d_un_devis_le_delai_repart_de_l_envoi(atelier):
    devis = await creer(atelier, await client_fictif(), "devis")
    facture = (await atelier.post(f"{R}/{devis['id']}/convert-to-invoice", json={})).json()
    assert await envoyer_le_5_janvier(atelier, facture) == "2027-02-04"
