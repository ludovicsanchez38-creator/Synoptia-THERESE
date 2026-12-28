"""Relecture du 28/12/2026, A10. L'échéance et la validité se corrigent dans la conversation comme à l'écran."""
import pytest

from tests.argent_094 import horloge
from tests.argent_094.gestes import (
    R,
    carte,
    changements,
    client_fictif,
    creer,
    emettre,
    ligne,
    lire,
    oui,
    pdf,
    poste,
)


@pytest.fixture
def atelier(client, monkeypatch, tmp_path):
    """Lundi 28 décembre 2026."""
    poste(monkeypatch, tmp_path)
    return client


async def test_prolonger_la_validite_d_un_devis_deja_envoye(atelier):
    devis = await creer(atelier, await client_fictif(), "devis")
    assert (await atelier.patch(f"{R}/{devis['id']}/devis-status", json={"status": "sent"})).status_code == 200
    la_carte = await carte(quoi="devis", geste="modifier", cible=devis["invoice_number"], due_date="2027-02-28")
    assert la_carte["element"].startswith("Devis DEV-") and "renvoie-le" in la_carte["a_savoir"]
    recu = await oui(la_carte)
    assert recu["success"] and "28/02/2027" in recu["message"] and "brouillon" not in recu["message"]
    vue = await lire(atelier, devis)
    assert (vue["status"], vue["due_date"][:10], vue["validite_jours"], vue["total_ttc"]) == ("sent", "2027-02-28", 62, 1200)


async def test_les_prix_d_un_devis_envoye_se_corrigent_ailleurs_et_c_est_dit(atelier):
    devis = await creer(atelier, await client_fictif(), "devis")
    await atelier.patch(f"{R}/{devis['id']}/devis-status", json={"status": "sent"})
    with pytest.raises(changements.Refus, match="se corrigent dans Devis et factures") as refus:
        await carte(quoi="devis", geste="modifier", cible=devis["invoice_number"], remise_pourcent=10)
    assert "Aucune modification possible" not in str(refus.value)


async def test_l_echeance_de_la_facture_du_solde(atelier):
    fiche = await client_fictif()
    devis = await creer(atelier, fiche, "devis")
    await emettre(atelier, await creer(atelier, fiche, lignes=[ligne("Acompte", prix=300.0)], acompte_sur=devis["invoice_number"]))
    vue = await lire(atelier, devis)
    solde = (await atelier.post(f"{R}/{devis['id']}/convert-to-invoice", json={"solde_attendu": vue["solde"]["empreinte"]})).json()
    assert (await oui(await carte(quoi="facture", geste="modifier", cible=solde["id"], due_date="2027-02-15", purchase_order="BC-12")))["success"]
    emise = await emettre(atelier, solde)
    assert (emise["due_date"][:10], emise["purchase_order"], emise["total_ttc"]) == ("2027-02-15", "BC-12", 840)
    with pytest.raises(changements.Refus, match="reprennent le devis"):
        await carte(quoi="facture", geste="modifier", cible=(await _un_solde(atelier))["id"], remise_pourcent=10)


async def _un_solde(client):
    fiche = await client_fictif("Paul", "Roux")
    devis = await creer(client, fiche, "devis")
    await emettre(client, await creer(client, fiche, lignes=[ligne("Acompte", prix=100.0)], acompte_sur=devis["invoice_number"]))
    vue = await lire(client, devis)
    return (await client.post(f"{R}/{devis['id']}/convert-to-invoice", json={"solde_attendu": vue["solde"]["empreinte"]})).json()


async def test_une_note_de_paiement_emmene_l_echeance(atelier):
    """Le papier disait « Paiement à réception » et, dessous, « Paiement au plus tard le 27/01/2027 »."""
    piece = await creer(atelier, await client_fictif())
    la_carte = await carte(quoi="facture", geste="modifier", cible=piece["id"], notes="Paiement à réception de la facture")
    assert "Échéance : 28/12/2026" in la_carte["apres"] and "suit ta note" in la_carte["a_savoir"]
    assert (await oui(la_carte))["success"]
    horloge.regler(2027, 1, 5)
    papier = await pdf(atelier, await emettre(atelier, piece))
    assert "Date d’échéance 05/01/2027" in papier and "27/01/2027" not in papier and "28/12/2026" not in papier
    autre = await creer(atelier, await client_fictif())
    la_carte = await carte(quoi="facture", geste="modifier", cible=autre["id"], notes="Accès par la cour")
    assert "Échéance" not in la_carte["apres"]


async def test_une_note_de_delai_puis_un_prix_dans_la_meme_reponse(atelier):
    """Deux corrections groupées sur une carte : l'échéance tirée de la note reste un délai, elle se recompte à l'envoi."""
    from app.services.changements_factures import CorrectionsDuTour

    from tests.argent_094.gestes import get_session_context

    piece = await creer(atelier, await client_fictif())
    lot, base = CorrectionsDuTour(), {"quoi": "facture", "geste": "modifier", "cible": piece["id"]}
    async with get_session_context() as session:
        premiere = await lot.preparer({**base, "notes": "Payable à 45 jours"}, session, None, "global", None)
        lot.cartes[premiere["_cible"]["id"]] = premiere
        groupee = await lot.preparer({**base, "ligne": "1", "unit_price_ht": 900}, session, None, "global", None)
    assert "Échéance : 11/02/2027" in groupee["apres"] and "1\u00a0080,00" in groupee["apres"]
    assert (await oui(groupee))["success"]
    assert (await lire(atelier, piece))["echeance_choisie"] is False
    horloge.regler(2027, 1, 5)
    assert (await emettre(atelier, piece))["due_date"][:10] == "2027-02-19"
