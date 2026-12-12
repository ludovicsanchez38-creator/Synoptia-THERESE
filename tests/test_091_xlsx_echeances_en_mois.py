"""Les échéances en mois dans le fichier Excel et sur la carte de confirmation."""

from datetime import datetime

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.code_executor import LivrableFaux
from app.services.skills.formules_tableur import verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

INVENTAIRE = """| Poste | Date d’achat | Prix HT (€) | Garantie (mois) | Fin de garantie |
|---|---|---|---|---|
| Poste A | 01/12/2026 | 850 | 24 | =EDATE(B4,C4/0+24) |
| Poste B | 03/12/2026 | 960 | 24 | =EDATE(B5,24) |
| Total du parc | | =SUM(C4:C5) | | |"""


@pytest.mark.asyncio
async def test_la_garantie_utilise_sa_duree_en_mois_sur_la_carte_et_dans_le_fichier(tmp_path):
    params = SkillParams(title="Inventaire du parc informatique", content=INVENTAIRE)
    outil = XlsxSkill(tmp_path)
    apercu = outil.construire_classeur(params)
    assert not list(tmp_path.glob("*.xlsx"))
    fichier = (await outil.execute(params)).file_path
    assert verifier_classeur(fichier) == []
    livre = load_workbook(fichier)
    try:
        for ws in (apercu.active, livre.active):
            assert ws["B4"].value == datetime(2026, 12, 1)
            assert ws["E4"].value == "=EDATE(B4,D4)"
            assert ws["E5"].value == "=EDATE(B5,24)"
            assert ws["E4"].number_format == "DD/MM/YYYY"
            assert ws["C6"].value == "=SUM(C4:C5)"
    finally:
        apercu.close()
        livre.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("contenu", [
    INVENTAIRE.replace("Garantie (mois)", "Quantité"),
    INVENTAIRE.replace("Garantie (mois)", "Garantie (jours)"),
    INVENTAIRE.replace("C4/0+24", "C4/0+36"),
    INVENTAIRE.replace("C4/0+24", "C4/(12-12)"),
    INVENTAIRE.replace("C4/0+24", "C4/E4"),
])
async def test_une_duree_erronee_sans_correction_certaine_empeche_la_livraison(tmp_path, contenu):
    with pytest.raises(LivrableFaux, match=r"E4 .*donne (#DIV/0!|référence circulaire)"):
        await XlsxSkill(tmp_path).execute(SkillParams(title="Inventaire", content=contenu))
    assert not list(tmp_path.glob("*.xlsx"))


@pytest.mark.asyncio
@pytest.mark.parametrize("duree", ["C4/100+24", "IFERROR(C4/0,24)", "IF(C4=0,C4/0,24)"])
async def test_une_duree_calculee_ou_protegee_reste_inchangee(tmp_path, duree):
    contenu = INVENTAIRE.replace("C4/0+24", duree)
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Inventaire", content=contenu))
    livre = load_workbook(resultat.file_path)
    try:
        assert livre.active["E4"].value == f"=EDATE(B4,{duree})"
    finally:
        livre.close()


@pytest.mark.asyncio
async def test_une_duree_non_evaluable_ne_masque_pas_une_date_invalide(tmp_path):
    contenu = INVENTAIRE.replace("B4,C4/0+24", "A4,MONTH(B4)")
    with pytest.raises(LivrableFaux, match=r"E4 .*donne #VALUE!"):
        await XlsxSkill(tmp_path).execute(SkillParams(title="Inventaire", content=contenu))
    assert not list(tmp_path.glob("*.xlsx"))
