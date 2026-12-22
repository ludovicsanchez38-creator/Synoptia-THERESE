"""0.93, Plateau (passe 3) : « mets les impayés en rouge » dans un suivi encore vide.

THÉRÈSE renvoyait la personne à « Mise en forme conditionnelle > Nouvelle
règle ». Données inventées.
"""
from pathlib import Path

import openpyxl
import pytest
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from app.services.skills.couleur_d_etat import etat_vise
from app.services.skills.demande_de_document import (
    ASPECT_INCHANGE,
    note_sur_l_aspect,
    poser_la_demande,
)

SUIVI = "| Client | Vélo | Prix (€) | Payé ou non |\n| --- | --- | --- | --- |\n" + "|  |  |  |  |\n" * 6
DEMANDE = "Ajoute la caution et mets les impayés en rouge"


@pytest.mark.parametrize("passage,entetes,attendu", [
    ("impayés", ["Client", "Payé ou non"], (1, True, "payé")), ("les non réglés", ["Réglé", "Client"], (0, True, "réglé")),
    ("payés", ["Client", "Statut"], None), ("vélos rendus", ["Rendu le", "Vélo"], (0, False, "rendu")), ("Total", ["Total"], None)])
def test_l_etat_se_lit_dans_l_en_tete(passage, entetes, attendu):
    assert etat_vise(passage, entetes) == attendu


async def test_les_impayes_rougissent_quand_on_remplit():
    arguments = {"format": "xlsx", "title": "Suivi", "content": SUIVI, "style": "Les impayés en rouge"}
    poser_la_demande(arguments, [DEMANDE])
    note = note_sur_l_aspect(arguments, DEMANDE)
    assert "une règle qui colore toute ligne" in note and ASPECT_INCHANGE not in arguments
    await init_skills()
    reponse = await get_skills_registry().execute(
        "xlsx-pro", SkillExecuteRequest(prompt="Suivi", title="Suivi", context={k: v for k, v in arguments.items() if k.startswith("_")}), SUIVI)
    assert reponse.success, reponse.error
    f = openpyxl.load_workbook(Path(get_skills_registry().output_dir) / reponse.file_name).worksheets[0]
    entete = next(r[0].row for r in f.iter_rows() if r[0].value == "Client")
    regles = [(str(x.sqref), r) for x in f.conditional_formatting for r in x.rules if r.formula and "non" in r.formula[0]]
    assert len(regles) == 1
    plage, regle = regles[0]
    assert plage.startswith(f"A{entete + 1}:D") and f'LOWER(TRIM($D{entete + 1}))="non"' in regle.formula[0]
    assert regle.dxf.font.color.rgb.endswith("C2282D")
