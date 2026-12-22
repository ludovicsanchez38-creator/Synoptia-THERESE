"""0.90.2 (décision de Ludo du 08/12) : un taux écrit en centièmes devient
une vraie fraction au format pourcentage.

Avant : « Taux (%) » à 5, format `0" %"`, honoraires `=B4*C4/100`. Retaper
« 6 % » dans la cellule enregistrait 0,06 et rendait le calcul cent fois trop
petit (lot docs6, LibreOffice). Après : la cellule contient 0,05 au format
`0%`, la formule devient `=B4*C4`. Une lecture non comprise garde l'ancien
affichage ; un recalcul qui bouge annule la conversion.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills import xlsx_generator
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import (
    reparer_classeur,
    valeurs_des_formules,
    verifier_classeur,
)
from app.services.skills.taux_en_fraction import reecrire_lecteur, reecrire_taux_calcule
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import Workbook, load_workbook

TVA_UN_TAUX = """| Article | HT (€) | TVA (%) | TVA (€) | TTC (€) |
|---|---|---|---|---|
| Clavier | 80 | 20 | =B2*C2/100 | =B2+D2 |
| Écran | 250 | 20 | =B3*C3/100 | =B3+D3 |
| Total | =SUM(B2:B3) | | =SUM(D2:D3) | =SUM(E2:E3) |
"""

TVA_PLUSIEURS_TAUX = """| Article | HT (€) | Taux TVA (%) | TTC (€) |
|---|---|---|---|
| Formation | 1000 | 20 | =B2*(1+C2/100) |
| Repas | 150 | 10 | =B3*(1+C3/100) |
| Livres | 40 | 5.5 | =B4*(1+C4/100) |
"""

COMMISSION = """| Vendeur | Ventes (€) | Commission (%) | Commission (€) |
|---|---|---|---|
| Léa | 12000 | 5 | =C2*B2/100 |
| Hugo | 8000 | 5 | =C3*B3/100 |
"""

PARTS = """| Associé | Part (%) | Bénéfice (€) |
|---|---|---|
| Inès | 22.5 | =B2*40000/100 |
| Paul | 77.5 | =B3*40000/100 |
| Total | =SUM(B2:B3) | =SUM(C2:C3) |
"""

# Une comparaison lit le taux sans « /100 » : sens incertain, rien ne change.
KARIM = """| Poste | Montant (€) | Part du budget (%) |
|---|---|---|
| Transport | 8130 | =B2/$B$6*100 |
| Hébergement | 16260 | =B3/$B$6*100 |
| Repas | 7810 | =B4/$B$6*100 |
| Divers | 4000 | =B5/$B$6*100 |
| Total | =SUM(B2:B5) | =SUM(C2:C5) |
"""

INCOMPRIS = """| Bien | Prix (€) | Taux (%) | Honoraires (€) |
|---|---|---|---|
| T3 | 285000 | 5 | =IF(C2>4,B2*C2/100,0) |
| Studio | 145000 | 6 | =IF(C3>4,B3*C3/100,0) |
"""


async def _classeur(tmp_path: Path, contenu: str):  # type: ignore[no-untyped-def]
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Essai", content=contenu))
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    wb = load_workbook(chemin)
    return wb, wb.active


@pytest.mark.asyncio
async def test_tva_a_un_taux(tmp_path: Path) -> None:
    wb, ws = await _classeur(tmp_path, TVA_UN_TAUX)
    assert [ws["C4"].value, ws["C5"].value] == [0.2, 0.2]
    assert {ws["C4"].number_format, ws["C5"].number_format} == {"0%"}
    assert ws["D4"].value == "=B4*C4"
    valeurs = valeurs_des_formules(wb)
    assert valeurs[(ws.title, 4, 4)] == pytest.approx(16)
    assert valeurs[(ws.title, 6, 5)] == pytest.approx(396)


@pytest.mark.asyncio
async def test_tva_a_plusieurs_taux_selon_la_ligne(tmp_path: Path) -> None:
    wb, ws = await _classeur(tmp_path, TVA_PLUSIEURS_TAUX)
    assert [ws.cell(row=r, column=3).value for r in (4, 5, 6)] == [0.2, 0.1, 0.055]
    assert [ws.cell(row=r, column=3).number_format for r in (4, 5, 6)] == ["0%", "0%", "0.0\\ %"]
    assert ws["D6"].value == "=B6*(1+C6)"
    valeurs = valeurs_des_formules(wb)
    assert [valeurs[(ws.title, r, 4)] for r in (4, 5, 6)] == pytest.approx([1200, 165, 42.2])


@pytest.mark.asyncio
async def test_commission_a_5_pour_cent(tmp_path: Path) -> None:
    wb, ws = await _classeur(tmp_path, COMMISSION)
    assert ws["C4"].value == 0.05
    assert ws["C4"].number_format == "0%"
    assert ws["D4"].value == "=C4*B4"
    assert valeurs_des_formules(wb)[(ws.title, 4, 4)] == pytest.approx(600)


@pytest.mark.asyncio
async def test_part_a_22_5_pour_cent_et_son_total(tmp_path: Path) -> None:
    wb, ws = await _classeur(tmp_path, PARTS)
    assert [ws["B4"].value, ws["B5"].value] == [0.225, 0.775]
    assert ws["B4"].number_format == "0.0\\ %"
    assert ws["C4"].value == "=B4*40000"
    assert ws["B6"].value == "=SUM(B4:B5)"
    valeurs = valeurs_des_formules(wb)
    assert valeurs[(ws.title, 4, 3)] == pytest.approx(9000)
    assert valeurs[(ws.title, 6, 2)] == pytest.approx(1)


@pytest.mark.asyncio
async def test_lecture_incomprise_garde_5_sans_signe(tmp_path: Path) -> None:
    """Retouche du 08/12 : le repli n'affiche plus « 5 % » sur le nombre 5,
    qui inviterait à taper « 6 % » (0,06). « 5 » sous « Taux (%) » se change
    en tapant 6."""
    wb, ws = await _classeur(tmp_path, INCOMPRIS)
    assert ws["C4"].value == 5
    assert ws["C4"].number_format == "0"
    assert "%" not in ws["C5"].number_format
    assert ws["D4"].value == "=IF(C4>4,B4*C4/100,0)"
    assert valeurs_des_formules(wb)[(ws.title, 4, 4)] == pytest.approx(14250)


@pytest.mark.asyncio
async def test_un_recalcul_qui_bouge_annule_la_conversion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La garde : une réécriture fausse (simulée) n'est jamais livrée."""
    reelle = xlsx_generator.fractions_des_taux

    def fausse(wb, cibles):  # type: ignore[no-untyped-def]
        nouvelles = reelle(wb, cibles)
        assert nouvelles
        nouvelles[(cibles[0][0], 4, 4)] = "=C4*B4*2"
        return nouvelles

    monkeypatch.setattr(xlsx_generator, "fractions_des_taux", fausse)
    _wb, ws = await _classeur(tmp_path, COMMISSION)
    assert ws["C4"].value == 5
    assert ws["C4"].number_format == "0"
    assert ws["D4"].value == "=C4*B4/100"


@pytest.mark.asyncio
async def test_repli_d_une_part_calculee_garde_sa_decimale_sans_signe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Conversion non tentée : `=B4/$B$8*100` affiché 22,4 sans « % »."""
    monkeypatch.setattr(xlsx_generator, "fractions_des_taux", lambda wb, cibles: None)
    _wb, ws = await _classeur(tmp_path, KARIM)
    assert ws["C4"].value == "=B4/$B$8*100"
    assert {ws.cell(row=r, column=3).number_format for r in range(4, 9)} == {"0.0"}


def test_chemin_code_le_signe_ecrit_tombe_sur_un_taux_en_centiemes(tmp_path: Path) -> None:
    """Classeur écrit par le code du modèle : 5 au format `0" %"` perd son
    signe écrit ; un vrai pourcentage (0,05 au format `0%`) ne change pas ;
    aucune valeur ni formule ne bouge."""
    wb = Workbook()
    ws = wb.active
    ws.append(["Bien", "Prix", "Taux (%)", "Honoraires", "Vrai taux"])
    ws.append(["T3", 285000, 5, "=B2*C2/100", 0.05])
    ws.append(["Studio", 145000, 22.5, "=B3*C3/100", 0.225])
    ws.append(["Part", 1, "=B3/B2*100", None, None])
    ws["C2"].number_format = '0" %"'
    ws["C3"].number_format = '0.0" %"'
    ws["C4"].number_format = '0.0\\ \\%'
    ws["E2"].number_format = "0%"
    ws["E3"].number_format = "0.0%"
    chemin = tmp_path / "code.xlsx"
    wb.save(chemin)
    assert reparer_classeur(chemin) == []
    ws = load_workbook(chemin).active
    assert [ws["C2"].value, ws["C3"].value, ws["D2"].value] == [5, 22.5, "=B2*C2/100"]
    assert [ws["C2"].number_format, ws["C3"].number_format, ws["C4"].number_format] == [
        "0", "0.0", "0.0"
    ]
    assert [ws["E2"].number_format, ws["E3"].number_format] == ["0%", "0.0%"]


@pytest.mark.parametrize(
    ("formule", "attendue"),
    [
        ("=B4*C4/100", "=B4*C4"),
        ("=C4*B4/100", "=C4*B4"),
        ("=B4*(1+C4/100)", "=B4*(1+C4)"),
        ("=ROUND(B4*$C$4/100,2)", "=ROUND(B4*$C$4,2)"),
        ("=-C4/100*B4", "=-C4*B4"),
        ("=B4*Feuil1!C4/100", "=B4*Feuil1!C4"),
        ("=B4*2", "=B4*2"),  # ne lit aucun taux : inchangée
        ("=B4/C4/100", None),  # le taux divise
        ("=C4^2/100", None),  # puissance
        ("=SUM(C4:C5)/100", None),  # plage
        ("=B4*C4", None),  # aucun « /100 »
        ("=C4*C5/100", None),  # deux taux, un seul « /100 »
    ],
)
def test_reecriture_des_lecteurs(formule: str, attendue: str | None) -> None:
    cibles = {("Feuil1", 4, 3), ("Feuil1", 5, 3)}
    assert reecrire_lecteur(formule, "Feuil1", cibles) == attendue


@pytest.mark.parametrize(
    ("formule", "attendue"),
    [
        ("=B4/$B$8*100", "=B4/$B$8"),
        ("=100*B4/B8", "=B4/B8"),
        ("=ROUND(B4/B8*100,1)", "=ROUND(B4/B8,3)"),
        ("=100/B4", None),
        ("=B4+B5*100", None),
    ],
)
def test_reecriture_des_taux_calcules(formule: str, attendue: str | None) -> None:
    assert reecrire_taux_calcule(formule) == attendue


def test_chemin_code_avec_graphique_le_signe_seul_ne_refuse_rien(tmp_path: Path) -> None:
    """Réenregistrer perdrait le graphique : le signe reste, sans refus."""
    from openpyxl.chart import BarChart, Reference

    wb = Workbook()
    ws = wb.active
    ws.append(["Bien", "Taux (%)"])
    ws.append(["T3", 5])
    ws["B2"].number_format = '0" %"'
    graphique = BarChart()
    graphique.add_data(Reference(ws, min_col=2, min_row=1, max_row=2), titles_from_data=True)
    ws.add_chart(graphique, "D2")
    chemin = tmp_path / "graphique.xlsx"
    wb.save(chemin)
    assert reparer_classeur(chemin) == []
    assert load_workbook(chemin).active["B2"].number_format == '0" %"'
