"""Relecture du 28/12/2026, A2. Un paiement noté par erreur, ou un chèque revenu impayé, se retire : à l'écran et dans la conversation."""
import pytest
from app.services import changements_paiements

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
    outil,
    payer,
    pdf,
    poste,
)


@pytest.fixture
async def facture(client, monkeypatch, tmp_path):
    poste(monkeypatch, tmp_path)
    return await emettre(client, await creer(client, await client_fictif(), lignes=[ligne(prix=2000.0)]))


async def retirer(client, facture, montant, jour="2026-12-28"):
    return await client.post(f"{R}/{facture['id']}/retirer-versement", json={"date": jour, "montant": montant})


async def test_mille_au_lieu_de_cent(client, facture):
    assert (await payer(client, facture, 1000.0)).status_code == 200
    rep = await retirer(client, facture, 1000.0)
    assert rep.status_code == 200
    assert (rep.json()["status"], rep.json()["reste_du"], rep.json()["versements"]) == ("sent", 2400, [])
    assert (await payer(client, facture, 100.0)).status_code == 200
    vue = await lire(client, facture)
    assert (vue["status"], vue["montant_regle"], vue["reste_du"]) == ("partial", 100, 2300)
    assert (await client.get("/api/dashboard/semaine")).json()["encaisse_du_mois"] == {"EUR": 100}
    assert "Reste dû 2 300,00 €" in await pdf(client, facture)


async def test_le_second_cheque_revient_impaye(client, facture):
    assert (await payer(client, facture, 900.0)).status_code == 200
    assert (await payer(client, facture, 1500.0)).json()["status"] == "paid"
    rep = await retirer(client, facture, 1500.0)
    assert (rep.json()["status"], rep.json()["reste_du"], rep.json()["payment_date"]) == ("partial", 1500, None)
    assert [v["montant"] for v in rep.json()["versements"]] == [900]
    # Et le premier ensuite, pas à pas.
    assert (await retirer(client, facture, 900.0)).json()["status"] == "sent"
    assert (await retirer(client, facture, 900.0)).status_code == 409


async def test_payee_d_un_clic_par_erreur(client, facture):
    assert (await client.patch(f"{R}/{facture['id']}/mark-paid", json={"payment_date": "2026-12-28"})).status_code == 200
    rep = await retirer(client, facture, 2400.0)
    assert rep.status_code == 200 and rep.json()["status"] == "sent" and rep.json()["reste_du"] == 2400
    horloge.regler(2027, 2, 10)
    assert (await lire(client, facture))["status"] == "overdue"


async def test_un_autre_paiement_ne_part_pas_a_sa_place(client, facture):
    """L'écran montrait 1 000 €. Un second paiement a été noté depuis, dans la conversation."""
    assert (await payer(client, facture, 1000.0)).status_code == 200
    assert (await payer(client, facture, 300.0)).status_code == 200
    rep = await retirer(client, facture, 1000.0)
    assert rep.status_code == 409 and "ont changé" in rep.text
    assert (await lire(client, facture))["montant_regle"] == 1300


async def test_dans_la_conversation(client, facture):
    assert (await payer(client, facture, 1000.0)).status_code == 200
    demande = {"quoi": "paiement", "geste": "annuler", "cible": "Zoé Vidal"}
    changements_paiements.verifier_demande(demande, "Je me suis trompée, ce n’était pas 1 000 € mais 100")
    la_carte = await carte(**demande)
    assert "Reçu le 28/12/2026 : 1\u00a0000,00" in la_carte["avant"] and "Reste dû 2\u00a0400,00" in la_carte["apres"]
    assert (await lire(client, facture))["montant_regle"] == 1000, "rien ne s'écrit avant l'accord"
    recu = await oui(la_carte)
    assert recu["success"] and "2\u00a0400,00" in recu["message"]
    assert not (await oui(la_carte))["success"], "un second oui ne retire rien de plus"
    vue = await lire(client, facture)
    assert (vue["status"], vue["reste_du"]) == ("sent", 2400)
    with pytest.raises(changements.Refus, match="Aucun paiement"):
        await carte(**{**demande, "cible": facture["invoice_number"]})


async def test_seul_le_dernier_se_retire(client, facture):
    assert (await payer(client, facture, 1000.0)).status_code == 200
    assert (await payer(client, facture, 300.0)).status_code == 200
    base = {"quoi": "paiement", "geste": "annuler", "cible": facture["invoice_number"]}
    with pytest.raises(changements.Refus, match="dernier paiement noté est de 300,00"):
        await carte(**base, montant=1000)
    assert (await oui(await carte(**base, montant=300, date="2026-12-28")))["success"]
    assert "1000.00 EUR le 2026-12-28, reste dû : 1400.00 EUR" in await outil("search_invoices", query=facture["invoice_number"])
