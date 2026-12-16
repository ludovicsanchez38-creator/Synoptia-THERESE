"""0.92, vague de personas du 16/12 (défaut D-04) : un classeur livré avec 21
formules en erreur, que l'avertissement minimisait.

Constat (Karim, Kimi) : la feuille de résumé cherche des dates
(`INDEX(B:B,MATCH(DATE(2026,9,30),A:A,1))`, `AVERAGEIFS(B:B,A:A,">="&DATE(…))`)
dans les colonnes de sa propre feuille, qui ne portent que des libellés, au
lieu de la feuille des données. À l'ouverture : #N/A et #DIV/0! partout, et
les calculs qui en dépendent aussi. Le petit évaluateur du contrôle ne savait
calculer ni DATE, ni INDEX, ni MATCH, ni MAXIFS : il ne concluait rien, et le
fichier partait.

Données inventées : une action fictive, une série fabriquée.
"""
from datetime import datetime, timedelta

import openpyxl
import pytest
from app.services.skills.formules_tableur import valeurs_des_formules, verifier_classeur


def _classeur(tmp_path, *, source: str):
    """Données sur une feuille, résumé mensuel sur l'autre ; `source` : préfixe des plages lues."""
    wb = openpyxl.Workbook()
    donnees = wb.active
    donnees.title = "Données"
    donnees.append(["Date", "Clôture"])
    jour = datetime(2026, 9, 14)
    for i in range(64):
        while jour.weekday() >= 5:
            jour += timedelta(days=1)
        donnees.append([jour, round(47 + (i % 9) * 0.31 + i * 0.05, 2)])
        jour += timedelta(days=1)
    resume = wb.create_sheet("Résumé")
    resume.append(["Mois", "Dernier cours", "Moyenne", "Plus haut", "Variation"])
    for ligne, (mois, fin) in enumerate([(9, 30), (10, 31), (11, 30)], start=2):
        resume.append([
            f"Mois {mois}",
            f"=INDEX({source}B:B,MATCH(DATE(2026,{mois},{fin}),{source}A:A,1))",
            f'=AVERAGEIFS({source}B:B,{source}A:A,">="&DATE(2026,{mois},1),{source}A:A,"<="&DATE(2026,{mois},{fin}))',
            f'=_xlfn.MAXIFS({source}B:B,{source}A:A,">="&DATE(2026,{mois},1),{source}A:A,"<="&DATE(2026,{mois},{fin}))',
            f"=(B{ligne}-C{ligne})/C{ligne}",
        ])
    resume["A6"] = "Plus haut de la période"
    resume["B6"] = "=MAX(B2:B4)"
    chemin = tmp_path / f"cours-{'juste' if source else 'faux'}.xlsx"
    wb.save(chemin)
    return chemin


def test_des_recherches_sur_des_colonnes_de_libelles_sont_dites_fausses(tmp_path):
    erreurs = verifier_classeur(_classeur(tmp_path, source=""))
    texte = "\n".join(erreurs)
    # Les recherches de dates dans des libellés, et ce qui en dépend.
    for cellule in ("B2", "B3", "B4", "C2", "C3", "C4", "E2", "E3", "E4", "B6"):
        assert f"Résumé!{cellule} " in texte, (cellule, texte)
    assert "#N/A" in texte and "#DIV/0!" in texte
    # MAXIFS sans correspondance rend 0 dans le tableur : pas une erreur.
    assert "Résumé!D2 " not in texte


def test_les_memes_recherches_sur_la_feuille_des_donnees_sont_justes(tmp_path):
    chemin = _classeur(tmp_path, source="'Données'!")
    assert verifier_classeur(chemin) == []
    wb = openpyxl.load_workbook(chemin)
    valeurs = valeurs_des_formules(wb)
    feuille = wb["Données"]
    septembre = [feuille.cell(row=r, column=2).value for r in range(2, 66)
                 if feuille.cell(row=r, column=1).value.month == 9]
    assert valeurs[("Résumé", 2, 2)] == pytest.approx(septembre[-1])
    assert valeurs[("Résumé", 2, 3)] == pytest.approx(sum(septembre) / len(septembre))
    assert valeurs[("Résumé", 2, 4)] == pytest.approx(max(septembre))


def test_match_exact_et_index_a_deux_dimensions(tmp_path):
    wb = openpyxl.Workbook()
    f = wb.active
    f.title = "T"
    f.append(["Magasin", "Total", "Rang"])
    for n, total in [("Nord", 120), ("Sud", 80), ("Est", 95)]:
        f.append([n, total, None])
    f["E1"] = '=INDEX(A2:C4,MATCH("sud",A2:A4,0),2)'
    f["E2"] = '=MATCH("Ouest",A2:A4,0)'
    f["E3"] = "=INDEX(A2:C4,5,1)"
    chemin = tmp_path / "t.xlsx"
    wb.save(chemin)
    valeurs = valeurs_des_formules(openpyxl.load_workbook(chemin))
    assert valeurs[("T", 1, 5)] == 80
    assert valeurs[("T", 2, 5)] == "erreur #N/A"
    assert valeurs[("T", 3, 5)] == "erreur #REF!"
