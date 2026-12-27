"""j-courrier-011. Raccord de la carte projet sur double, indépendamment de son module métier."""

import json
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from app.services import changements

MODULE = "app.services.changements_projets"


def charger(monkeypatch, metier):
    monkeypatch.setitem(sys.modules, MODULE, metier)
    return SimpleNamespace(**runpy.run_path(changements.__file__))


@pytest.mark.parametrize("geste", ["modifier", "terminer"])
async def test_projet_renomme_ou_termine_apres_accord_seulement(monkeypatch, geste):
    valeurs = {"titre": "Les Tilleuls"} if geste == "modifier" else {}
    apres = "Les Tilleuls" if valeurs else "terminé"
    metier = SimpleNamespace(
        preparer=AsyncMock(return_value=changements._Carte("Projet", {"id": "p"}, "Réfection", apres, valeurs=valeurs)),
        faire=AsyncMock(return_value="Projet mis à jour."),
    )
    outil = charger(monkeypatch, metier)
    assert "projet" in outil.PROPRIETES["quoi"]["enum"]
    assert "quoi=projet" in outil.DESCRIPTION
    arguments = {"quoi": "projet", "geste": geste, "cible": "Réfection", **valeurs}
    with pytest.raises(outil.Refus, match="terminer"):
        await outil.preparer({**arguments, "geste": "annuler"}, None, "fil")
    metier.preparer.assert_not_awaited()
    assert outil.texte_venu_d_ailleurs(arguments, "Réfection") is bool(valeurs)
    carte = await outil.preparer(arguments, None, "fil", "project", "p")
    metier.preparer.assert_awaited_once_with(
        arguments, geste, None, SimpleNamespace(conversation_id="fil", scope="project", scope_id="p"))
    assert carte["_cible"] == {"quoi": "projet", "id": "p"}
    assert carte["avant"] == "Réfection" and carte["apres"] == apres
    assert not json.loads(await outil.executer({**carte, "geste": "annuler"}, None))["success"]
    metier.faire.assert_not_awaited()
    assert json.loads(await outil.executer(carte, None)) == {"success": True, "message": "Projet mis à jour."}
    metier.faire.assert_awaited_once_with(geste, carte["_cible"], valeurs, carte, None)


async def test_le_module_absent_ne_propose_ni_ne_modifie_de_projet(monkeypatch):
    outil = charger(monkeypatch, None)
    assert "projet" not in outil.PROPRIETES["quoi"]["enum"]
    assert "quoi=projet" not in outil.DESCRIPTION
    with pytest.raises(outil.Refus):
        await outil.preparer({"quoi": "projet", "geste": "terminer", "cible": "Réfection"}, None, "fil")
    assert not json.loads(await outil.executer({"_cible": {"quoi": "projet", "id": "p"}, "geste": "terminer"}, None))["success"]
