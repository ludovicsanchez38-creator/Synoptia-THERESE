"""Relecture du 28/12/2026, A3. Une échéance demandée reste celle de la facture envoyée ; seul un délai se recompte à l'envoi."""
import json

import pytest
from app.models.entities import Invoice
from app.services import brouillon_facture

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


@pytest.fixture
def atelier(client, monkeypatch, tmp_path):
    """Lundi 28 décembre 2026."""
    poste(monkeypatch, tmp_path)
    return client


async def envoyer_le_5_janvier(client, piece):
    horloge.regler(2027, 1, 5)
    return (await emettre(client, piece))["due_date"][:10]


async def par_la_conversation(client, **champs):
    async with get_session_context() as session:
        prets, refus = await brouillon_facture.preparer_dans_le_fil(
            {"document_type": "facture", "contact_id": await client_fictif(), "lines": [ligne()], **champs}, session, "Fais la facture de Zoé", None)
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


async def test_la_date_donnee_a_la_creation_reste(atelier):
    assert await envoyer_le_5_janvier(atelier, await par_la_conversation(atelier, due_date="2027-01-31")) == "2027-01-31"


async def test_la_date_saisie_a_l_ecran_reste(atelier):
    neuve = await creer(atelier, await client_fictif(), due_date="2027-01-31")
    modifiee = await creer(atelier, await client_fictif(), due_date="2027-01-27")  # le délai proposé par le formulaire
    assert modifiee["echeance_choisie"] is False
    rep = await atelier.put(f"{R}/{modifiee['id']}", json={"issue_date": "2026-12-28", "due_date": "2027-01-20"})
    assert rep.json()["echeance_choisie"] is True
    assert await envoyer_le_5_janvier(atelier, neuve) == "2027-01-31"
    assert await envoyer_le_5_janvier(atelier, modifiee) == "2027-01-20"


@pytest.mark.parametrize("champs,jours", [({}, 30), ({"due_date": "2027-01-27"}, 30), ({"notes": "Payable à 45 jours"}, 45), ({"notes": "Payable à réception"}, 0)])
async def test_un_delai_se_recompte_a_l_envoi(atelier, champs, jours):
    piece = await par_la_conversation(atelier, **champs)
    attendue = (horloge.VRAIE_D(2027, 1, 5) + horloge._dt.timedelta(days=jours)).isoformat()
    assert await envoyer_le_5_janvier(atelier, piece) == attendue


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
