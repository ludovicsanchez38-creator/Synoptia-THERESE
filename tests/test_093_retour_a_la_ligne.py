"""0.93, Plateau (passe 4) : « <br> » passe à la ligne, il ne s'imprime pas.

Un modèle n'a pas d'autre façon d'écrire deux lignes dans une case de tableau.
La balise sortait telle quelle dans Word, Excel, PowerPoint et PDF. Données inventées.
"""
from pathlib import Path

import openpyxl
import pytest
from app.services.file_parser import extract_text
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from app.services.skills.markdown_table import sans_balises_de_retour
from docx import Document
from pptx import Presentation

TEXTE = """## Signatures

Bonjour,<br>merci de signer ici.

- Lire<br/>puis signer

| Pour l’entreprise | Pour la résidence |
| --- | --- |
| Ada Fictive<br>Gérante | Bob Inventé <BR /> Syndic |
"""


async def _produire(fmt: str) -> Path:
    await init_skills()
    registre = get_skills_registry()
    rendu = await registre.execute(f"{fmt}-pro", SkillExecuteRequest(prompt="Un document à signer", title="Signatures"), TEXTE)
    assert rendu.success, rendu.error
    return Path(registre.get_file(rendu.file_id).file_path)


@pytest.mark.parametrize("fmt", ["docx", "xlsx", "pptx", "pdf"])
async def test_aucune_balise_ne_s_imprime(fmt):
    lu = (extract_text(await _produire(fmt)) or "").replace("<br>", "\n") if fmt == "docx" else extract_text(await _produire(fmt)) or ""
    assert "<br" not in lu.casefold()
    assert "Gérante" in lu and "Syndic" in lu


async def test_deux_lignes_dans_la_case():
    cases = [c.text for r in Document(str(await _produire("docx"))).tables[0].rows for c in r.cells]
    assert cases[2:] == ["Ada Fictive\nGérante", "Bob Inventé\nSyndic"]
    feuille = openpyxl.load_workbook(await _produire("xlsx")).active
    case = next(c for r in feuille.iter_rows() for c in r if c.value == "Ada Fictive\nGérante")
    assert case.alignment.wrap_text and feuille.row_dimensions[case.row].height >= 30
    tableau = next(f.table for d in Presentation(str(await _produire("pptx"))).slides for f in d.shapes if f.has_table)
    assert tableau.cell(1, 0).text == "Ada Fictive\nGérante"


def test_hors_d_un_tableau():
    assert sans_balises_de_retour("A<br>B\n- C <br/> D\n| E<br>F |") == "A\nB\n- C D\n| E<br>F |"
    assert sans_balises_de_retour("<br/> reste littéral") == "<br/> reste littéral"
    assert sans_balises_de_retour("rien à faire") == "rien à faire"
