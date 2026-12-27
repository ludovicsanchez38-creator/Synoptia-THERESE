"""Modifier un brouillon exige la carte du métier et son accord, comme les autres changements."""
import json
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app import services
from app.services import changements


@pytest.fixture
def branchement(monkeypatch):
    # Charger le dialogue seul avec un double du métier, sans toucher à l'outil de la session.
    metier = SimpleNamespace(
        PROPRIETES={"champ_du_brouillon": {"type": "string"}},
        preparer=AsyncMock(return_value=changements._Carte("Brouillon", {"id": "b1"}, "avant", "après", valeurs={"ligne": 2})),
        faire=AsyncMock(return_value="Brouillon corrigé"),
    )
    monkeypatch.setitem(sys.modules, "app.services.changements_factures", metier)
    monkeypatch.setattr(services, "changements_factures", metier, raising=False)
    return SimpleNamespace(**runpy.run_path(changements.__file__)), metier


@pytest.mark.parametrize("quoi", ["devis", "facture"])
async def test_seul_modifier_passe_par_la_carte_du_brouillon(branchement, quoi):
    outil, metier = branchement
    assert quoi in outil.PROPRIETES["quoi"]["enum"]
    assert outil.PROPRIETES["champ_du_brouillon"] == {"type": "string"}
    arguments = {"quoi": quoi, "geste": "modifier", "cible": "b1"}
    for interdit in ("annuler", "terminer"):
        with pytest.raises(outil.Refus, match="modifier"):
            await outil.preparer({**arguments, "geste": interdit}, None, "fil")
    metier.preparer.assert_not_awaited()
    carte = await outil.preparer(arguments, None, "fil")
    assert carte["avant"] == "avant" and carte["apres"] == "après"
    assert carte["_cible"] == {"quoi": quoi, "id": "b1"}
    assert metier.preparer.await_args.args[3].conversation_id == "fil"
    for interdit in ("annuler", "terminer"):
        assert not json.loads(await outil.executer({**carte, "geste": interdit}, None))["success"]
    metier.faire.assert_not_awaited()
    assert json.loads(await outil.executer(carte, None)) == {"success": True, "message": "Brouillon corrigé"}
    metier.faire.assert_awaited_once_with("modifier", carte["_cible"], {"ligne": 2}, carte, None)


@pytest.mark.parametrize("quoi", ["devis", "facture"])
def test_la_description_d_une_ligne_apres_un_document_vient_de_la_personne(quoi):
    arguments = {"quoi": quoi, "geste": "modifier", "description": "Façonnage du bois"}
    assert changements.texte_venu_d_ailleurs(arguments, "Ajoute une remise")
    assert not changements.texte_venu_d_ailleurs(arguments, "Remplace la ligne par façonnage du bois")
