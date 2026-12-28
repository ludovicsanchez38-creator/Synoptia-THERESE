"""Relecture du 28/12/2026, A4. La correction d'un brouillon d'acompte se vérifie avant la carte, pas après l'accord."""
import pytest

from tests.argent_094.gestes import (
    carte,
    changements,
    client_fictif,
    creer,
    emettre,
    ligne,
    lire,
    oui,
    poste,
)


@pytest.fixture
async def acompte(client, monkeypatch, tmp_path):
    """Un devis de 1 000 € HT à 20 %, un acompte de 50 % émis, un second de 20 % en brouillon."""
    poste(monkeypatch, tmp_path)
    fiche = await client_fictif()
    devis = await creer(client, fiche, "devis")
    await emettre(client, await creer(client, fiche, lignes=[ligne("Acompte de 50 %", prix=500.0)], acompte_sur=devis["invoice_number"]))
    return await creer(client, fiche, lignes=[ligne("Acompte de 20 %", prix=200.0)], acompte_sur=devis["invoice_number"])


@pytest.mark.parametrize("correction", [{"tva_rate": 10}, {"unit_price_ht": 600}, {"quantity": 3}])
async def test_ce_que_le_devis_ne_permet_pas_se_dit_sans_carte(client, acompte, correction):
    with pytest.raises(changements.Refus, match="dépasse le devis"):
        await carte(quoi="facture", geste="modifier", cible=acompte["id"], ligne="1", **correction)
    assert (await lire(client, acompte))["total_ttc"] == 240


@pytest.mark.parametrize("correction,total", [({"unit_price_ht": 500}, 600), ({"unit_price_ht": 150}, 180), ({"due_date": "2027-02-01"}, 240)])
async def test_la_carte_posee_s_execute(client, acompte, correction, total):
    la_carte = await carte(quoi="facture", geste="modifier", cible=acompte["id"], **({"ligne": "1"} if "unit_price_ht" in correction else {}), **correction)
    recu = await oui(la_carte)
    assert recu["success"], recu
    assert (await lire(client, acompte))["total_ttc"] == total
