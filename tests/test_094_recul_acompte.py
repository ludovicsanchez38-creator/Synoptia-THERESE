"""Un acompte versé se déduit du solde restant à régler."""

import pytest
from app.services.skills import init_skills

from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_cartes_voisines import demander


@pytest.mark.parametrize(("lignes", "attendu"), [
    ("Acompte reçu : 100 €\nAcompte versé : 80 €\nTotal : 190 €", 180),
    ("Bois : 200 €\nPose : 300 €\nAcompte versé : 80 €\nNet à payer : 580 €", 420),
    ("Total TTC : 500 €\nAcompte reçu : 80 €\nNet à payer : 500 €", 420),
])
def test_le_net_deduit_le_versement_et_le_total_des_acomptes_les_additionne(lignes, attendu):
    from app.services.skills.additions import additions_fausses

    [alerte] = additions_fausses(lignes)
    assert alerte.endswith(f"font {attendu}")
    assert not additions_fausses(lignes.rsplit(":", 1)[0] + f": {attendu} €")


@pytest.mark.parametrize(("verse", "net"), [(100, 400), (80, 420)])
async def test_le_net_a_payer_tient_compte_de_l_acompte(client, monkeypatch, verse, net):
    await init_skills()
    texte = f"# Travaux\n\n- Bois : 200 €\n- Pose : 300 €\n- Acompte versé : {verse} €\n\nNet à payer : {net} €"
    appel = outils(("generate_document", {"format": "docx", "title": "Travaux", "content": texte}))
    _, cartes, _, appels = await demander(client, monkeypatch, "Fais-moi un Word de mes travaux avec le solde à payer", appel)
    assert len(cartes) == 1, appels[1]["messages"][-1]["content"]
    assert cartes[0]["arguments"]["content"] == texte
    assert "a_savoir" not in cartes[0]["arguments"]


@pytest.mark.parametrize("montant", ["80", "- 80"])
def test_un_solde_inexact_indique_le_net_apres_acompte(montant):
    from app.services.skills.additions import additions_fausses

    texte = f"Bois : 200 €\nPose : 300 €\nAcompte versé : {montant} €\nNet à payer : 430 €"
    assert additions_fausses(texte) == ["« Net à payer » dit 430, ses lignes font 420"]
