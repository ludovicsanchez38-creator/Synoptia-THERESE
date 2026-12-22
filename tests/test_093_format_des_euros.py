"""0.93, Plateau (passe 4) : un montant reste juste quand LibreOffice réenregistre le classeur.

En français, LibreOffice enregistre l'espace nue de « #,##0.00 "€" » comme un séparateur
de milliers : « 14 376,50 € » se rouvre en « 14,38 € ». Entre les guillemets, elle reste.
"""
import re

import openpyxl
import pytest
from app.services.file_parser import extract_text
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from app.services.skills.formules_tableur import FORMAT_EUROS, FORMAT_EUROS_CENTIMES

TABLEAU = """| Poste | Montant HT (€) | Prix |
| --- | --- | --- |
| Dalles | 14376.5 | 96,00 € |
| Haies | 1240 | 32 € |
| Total | =SUM(B2:B3) | |
"""


async def test_aucune_espace_nue_dans_un_format_de_montant():
    await init_skills()
    registre = get_skills_registry()
    rendu = await registre.execute("xlsx-pro", SkillExecuteRequest(prompt="Un chiffrage", title="Chiffrage"), TABLEAU)
    fichier = registre.get_file(rendu.file_id).file_path
    formats = {c.number_format for r in openpyxl.load_workbook(fichier).active.iter_rows() for c in r if "€" in c.number_format}
    assert formats, "les montants portent leur unité"
    assert all(" " not in re.sub(r'"[^"]*"', "", f) for f in formats), formats
    assert "96,00 €" in (extract_text(fichier) or "")


@pytest.mark.parametrize("format_", [FORMAT_EUROS, FORMAT_EUROS_CENTIMES, '#,##0.00 "€"', "#,##0.00\\ [$€-40C]"])
def test_le_montant_se_relit_avec_son_unite(tmp_path, format_):
    w = openpyxl.Workbook()
    w.active["A1"], w.active["A1"].number_format = 14376.5, format_
    w.save(tmp_path / "m.xlsx")
    assert re.search(r"14\u202f37[67](?:,50)? €", extract_text(tmp_path / "m.xlsx") or "")
