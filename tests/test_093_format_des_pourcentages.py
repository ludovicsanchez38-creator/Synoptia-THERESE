"""0.93 (décision de Ludo du 22/12) : « 5,5 % » reste 5,5 % quand LibreOffice réenregistre le classeur.

En français, il enregistre l'espace nue de « 0.0 % » en séparateur de milliers : le taux se
rouvrait à 0,0 %. Échappée, elle reste une espace. Même défaut, même remède que les euros (passe 4).
"""
import re

import openpyxl
import pytest
from app.services.file_parser import extract_text
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from app.services.skills.formules_tableur import format_pourcentage
from app.services.skills.taux_en_fraction import format_du_taux

TABLEAU = """| Poste | Montant HT (€) | TVA | Part (%) |
| --- | --- | --- | --- |
| Isolation | 14376.5 | 5,5 % | =B2/SUM(B$2:B$3) |
| Peinture | 1240 | 10 % | =B3/SUM(B$2:B$3) |
| Commission | 300 | 2,25 % | |
"""


def test_l_espace_est_toujours_echappee():
    assert [format_pourcentage(d) for d in (0, 1, 2)] == ["0%", "0.0\\ %", "0.00\\ %"]
    assert format_du_taux(0.055, 0) == "0.0\\ %" and format_du_taux(0.2, 0) == "0%"


async def _classeur():
    await init_skills()
    registre = get_skills_registry()
    rendu = await registre.execute("xlsx-pro", SkillExecuteRequest(prompt="Un chiffrage", title="Chiffrage"), TABLEAU)
    return registre.get_file(rendu.file_id).file_path


async def test_aucune_espace_nue_dans_un_pourcentage_livre():
    fichier = await _classeur()
    formats = {c.number_format for r in openpyxl.load_workbook(fichier).active.iter_rows() for c in r if "%" in c.number_format}
    assert {"0%", "0.0\\ %", "0.00\\ %"} <= formats
    assert all(" " not in re.sub(r'"[^"]*"|\\.', "", f) for f in formats), formats
    texte = extract_text(fichier) or ""
    assert "5,5 %" in texte.replace("\u202f", " ").replace("\xa0", " ")


@pytest.mark.parametrize(("format_", "lu"), [
    ("0.0\\ %", "5,5 %"), ("0.00\\ %", "5,50 %"), ('0.0" "%', "5,5 %"), ("0.0 %", "5,5 %"), ("0.0%", "5,5 %"), ("0\\ %", "6 %"),
])
def test_un_pourcentage_d_excel_ou_de_libreoffice_se_relit(tmp_path, format_, lu):
    """Les deux écrivent l'espace échappée en français : le taux joint se lisait « 0.055 »."""
    classeur = openpyxl.Workbook()
    classeur.active["A1"], classeur.active["A1"].number_format = 0.055, format_
    classeur.save(tmp_path / "taux.xlsx")
    assert lu in (extract_text(tmp_path / "taux.xlsx") or "")
