"""Relecture du 28/12/2026, A7 et A8. Ce que dit une phrase ou une note ne change ni la pièce ni son échéance à tort."""
import json
from datetime import timedelta

import pytest
from app.services import brouillon_facture

from tests.argent_094 import horloge
from tests.argent_094.gestes import (
    client_fictif,
    creer,
    emettre,
    get_session_context,
    ligne,
    lire,
    outil,
    poste,
)


@pytest.fixture
def atelier(client, monkeypatch, tmp_path):
    """Lundi 28 décembre 2026."""
    poste(monkeypatch, tmp_path)
    return client


async def preparer(demande, fiche, **champs):
    async with get_session_context() as session:
        return await brouillon_facture.preparer_dans_le_fil(
            {"document_type": "facture", "contact_id": fiche, "lines": [ligne(prix=500.0)], **champs}, session, demande, None)


# --- A7 : « le solde » n'est celui d'un devis que s'il y en a un -----------------------------------------


@pytest.mark.parametrize("demande", [
    "Fais la facture de Zoé : pose 500 €, le solde à régler à 30 jours",
    "Facture à Zoé 500 € de pose, elle a versé 200 €, le solde est à payer à réception",
    "Fais une facture de 500 € à Zoé pour le solde de tout compte",
])
async def test_une_facture_ordinaire_qui_parle_de_solde(atelier, demande):
    prets, refus = await preparer(demande, await client_fictif())
    assert refus is None and prets["lines"][0]["unit_price_ht"] == 500 and "solde_devis" not in prets


async def test_avec_un_acompte_facture_le_moteur_demande_encore_le_devis(atelier):
    """Facturer 500 € « pour le solde » à qui a déjà payé un acompte, c'est risquer de le facturer deux fois."""
    fiche = await client_fictif()
    devis = await creer(atelier, fiche, "devis")
    await emettre(atelier, await creer(atelier, fiche, lignes=[ligne("Acompte", prix=300.0)], acompte_sur=devis["invoice_number"]))
    _, refus = await preparer("Facture le solde à Zoé", fiche)
    assert "un seul devis" in refus
    prets, refus = await preparer(f"Facture le solde du {devis['invoice_number']}", fiche)
    assert refus is None and sum(x["total_ttc"] for x in prets["lines"]) == 840


# --- A8 : l'escompte et l'acompte ne sont pas le délai de la facture --------------------------------------


@pytest.mark.parametrize("note,jours", [
    ("Escompte de 2 % pour paiement comptant", 30), ("3 % d’escompte si paiement comptant, sinon net", 30),
    ("Acompte de 30 % réglé comptant à la commande", 30), ("Travaux réglés à réception du chantier par le maître d’œuvre", 30),
    ("Pas de paiement comptant : règlement à 60 jours", 60), ("Payable à 45 jours. Escompte de 2 % si paiement comptant", 45),
    ("Paiement comptant", 0), ("Paiement à réception de la facture", 0), ("Règlement par virement sous 8 jours", 8), ("Paiement : 45 jours", 45),
])
async def test_l_echeance_suit_le_delai_dit_et_lui_seul(atelier, note, jours):
    prets, refus = await preparer("Fais la facture de Zoé", await client_fictif(), notes=note)
    assert refus is None
    piece = await emettre(atelier, {"id": json.loads(await outil("create_invoice", **prets))["invoice_id"]})
    assert piece["due_date"][:10] == (horloge.aujourdhui() + timedelta(days=jours)).isoformat()
    horloge.avancer(jours=1)
    assert (await lire(atelier, piece))["status"] == ("overdue" if jours == 0 else "sent")
