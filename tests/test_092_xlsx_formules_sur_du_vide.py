"""0.92 (défauts du 14/12, point 3) : des formules qui ne lisent que des
cellules vides ne passent plus pour un livrable.

Avant : 64 lignes de dates, 2 cours, et des formules de variation et de
moyenne mobile gardées par `IF(B3="","",…)` ou `IFERROR(…,"")`. Aucune ne
donnait d'erreur, le contrôle après génération les laissait passer, et le
reçu disait « Document XLSX créé ». Le contrôle les compte maintenant et le
reçu dit lesquelles, et quelle colonne manque.

Données inventées : une action fictive, des cours fabriqués.
"""

from __future__ import annotations

import datetime
from pathlib import Path

import pytest
from app.services.skills import code_executor
from app.services.skills.base import SkillParams
from app.services.skills.bilan_classeur import bilan_du_classeur, bilan_du_fichier
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import Workbook


def cours_gardes(n: int, remplis: int) -> str:
    jour = datetime.date(2031, 3, 3)
    lignes = ["| Date | Cours (€) | Variation | Moyenne mobile 5 j |", "|---|---|---|---|"]
    for i in range(n):
        ligne = i + 2
        cours = f"{60 + (i * 5) % 11 + i * 0.2:.2f}" if i < remplis else ""
        variation = f'=IF(B{ligne}="","",B{ligne}/B{ligne - 1}-1)' if i else ""
        moyenne = f'=IFERROR(AVERAGE(B{ligne - 4}:B{ligne}),"")' if i >= 4 else ""
        lignes.append(f"| {jour.strftime('%d/%m/%Y')} | {cours} | {variation} | {moyenne} |")
        jour += datetime.timedelta(days=1)
    return "\n".join(lignes)


@pytest.mark.asyncio
async def test_soixante_quatre_dates_deux_cours_le_recu_le_dit(tmp_path):
    resultat = await XlsxSkill(tmp_path).execute(
        SkillParams(title="Action fictive", content=cours_gardes(64, remplis=2))
    )
    avis = resultat.avertissement or ""
    assert "ne lisent que des cellules vides" in avis
    assert "colonne « Cours (€) » : 2 valeurs sur 64 lignes" in avis
    bilan = bilan_du_fichier(Path(resultat.file_path))
    # 63 variations et 60 moyennes ; seules celles qui touchent un des deux cours lisent une donnée.
    assert bilan.formules == 123
    assert len(bilan.sur_du_vide) == 123 - 2 - 2


@pytest.mark.asyncio
async def test_une_serie_complete_ne_declenche_rien(tmp_path):
    resultat = await XlsxSkill(tmp_path).execute(
        SkillParams(title="Action fictive", content=cours_gardes(64, remplis=64))
    )
    assert resultat.avertissement is None


@pytest.mark.asyncio
async def test_le_fichier_produit_par_le_code_est_controle_aussi(tmp_path, monkeypatch):
    code = (
        "```python\nfrom openpyxl import Workbook\nwb = Workbook()\nws = wb.active\n"
        "ws.append(['Jour', 'Cours', 'Variation'])\n"
        "for i in range(2, 22):\n"
        "    ws.append([i - 1, 41.5 if i == 2 else None, f'=IF(B{i}=\"\",\"\",B{i}/B{i-1}-1)' if i > 2 else None])\n"
        "wb.save(output_path)\n```"
    )

    async def executer(code: str, output_path: str, *_a, **_k) -> None:
        exec(compile(code, "<classeur>", "exec"), {"output_path": output_path})  # noqa: S102 - code fabriqué par l'essai

    monkeypatch.setattr(code_executor, "execute_sandboxed", executer)
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Action fictive", content=code))
    assert resultat.gabarit_standard is False
    avis = resultat.avertissement or ""
    assert "18 formules sur 19 ne lisent que des cellules vides" in avis
    assert "colonne « Cours » : 1 valeur sur 20 lignes" in avis


def test_le_vide_se_suit_de_formule_en_formule_et_les_constantes_ne_comptent_pas():
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws["A1"], ws["B1"], ws["C1"] = "Prix", "TVA", "TTC"
    ws["B2"] = "=A2*0.2"
    ws["C2"] = "=A2+B2"
    ws["D2"] = "=TODAY()"
    ws["E2"] = "='Onglet absent'!A1"
    bilan = bilan_du_classeur(wb)
    assert bilan.sur_du_vide == ["B2", "C2"]
    ws["A2"] = 100
    assert bilan_du_classeur(wb).sur_du_vide == []
