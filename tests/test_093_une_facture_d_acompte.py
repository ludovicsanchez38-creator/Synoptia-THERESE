"""0.93 (Plateau, passe 10) : « 30 % tout de suite, prépare la facture » : 727,20 € annoncés, une facture de 1 696,80 € préparée.

Vu avec Mistral Large, qui avait écrit la commande entière moins l'acompte. Données inventées."""
import pytest
from app.services.brouillon_facture import preparer

COMMANDE = [{"description": "Mug gravé", "quantity": 180, "unit_price_ht": 11, "tva_rate": 20}, {"description": "Livraison", "quantity": 1, "unit_price_ht": 40, "tva_rate": 20}]


def _facture(*lignes, genre="facture"):
    return preparer({"document_type": genre, "lines": list(lignes)})


@pytest.mark.parametrize("dit", ["Acompte 30 % exigé à la commande", "Acompte de 30 % à la commande"])
def test_l_acompte_demande_ne_se_deduit_pas(dit):
    _, motif = _facture(*COMMANDE, {"description": dit, "quantity": 1, "unit_price_ht": -606, "tva_rate": 20})
    assert motif is not None and "une seule ligne positive" in motif and "606,00" in motif.replace("\u00a0", " ")


@pytest.mark.parametrize("dit", ["Acompte déjà réglé", "Acompte versé le 3 décembre", "Acompte FACT-2026-004", "Remise 30 %"])
def test_un_acompte_recu_se_deduit_toujours(dit):
    prets, motif = _facture(*COMMANDE, {"description": dit, "quantity": 1, "unit_price_ht": -606, "tva_rate": 20})
    assert motif is None and round(sum(x["quantity"] * x["unit_price_ht"] for x in prets["lines"]), 2) == 1414


def test_la_facture_d_acompte_tient_en_une_ligne():
    prets, motif = _facture({"description": "Acompte de 30 % sur le devis DEV-2026-001", "quantity": 1, "unit_price_ht": 606, "tva_rate": 20})
    assert motif is None and prets["lines"][0]["unit_price_ht"] == 606
