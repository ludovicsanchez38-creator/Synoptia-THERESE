"""Des tableurs tirés au hasard, écrits comme les modèles les écrivent : aucun n'est refusé, chaque total retombe sur le calcul fait à part.

Avant la 0.94, sur 150 tirages : 96 justes, 4 faux annoncés sans réserve, 50 refusés après l'accord."""
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import valeurs_des_formules, verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from app.services.tool_confirmations import refus_de_document

from tests.tableurs_094.fabrique import fabriquer, fabriquer_autre


@pytest.mark.parametrize("graine", range(0, 45))
@pytest.mark.parametrize("fabrique", [fabriquer, fabriquer_autre], ids=["devis", "autres"])
def test_chaque_total_tombe_juste(tmp_path, fabrique, graine):
    contenu, attendus, reglages = fabrique(graine)
    assert refus_de_document({"format": "xlsx", "title": "Suivi", "content": contenu}) is None
    classeur = XlsxSkill(tmp_path).construire_classeur(SkillParams(title="Suivi", content=contenu))
    assert verifier_classeur(classeur) == [], (reglages, contenu)
    calculees = valeurs_des_formules(classeur)
    lignes = [[calculees.get((ws.title, c.row, c.column), c.value) for c in rang] for ws in classeur for rang in ws.iter_rows()]
    # Une TVA arrondie au centime ligne à ligne s'écarte du calcul exact d'un demi-centime par ligne.
    marge = 0.0051 * (contenu.count("\n") if reglages["par_ligne"] else 2)
    for libelle, valeur in attendus:
        assert any(ligne[k] == libelle and any(isinstance(x, (int, float)) and abs(x - valeur) < marge for x in ligne)
                   for ligne in lignes for k in range(len(ligne)) if isinstance(ligne[k], str)), (libelle, valeur, reglages, contenu)
