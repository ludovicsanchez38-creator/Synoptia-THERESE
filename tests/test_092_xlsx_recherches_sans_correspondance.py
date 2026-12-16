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


# Rejeu réel de D-01 (Mistral) : trente relevés collés l'un sous l'autre,
# chacun avec sa ligne d'en-tête ; le modèle comptait une ligne de moins.
def _releves_colles(tmp_path, *, decale: bool):
    wb = openpyxl.Workbook()
    f = wb.active
    f.title = "Données"
    f.append(["Récapitulatif"])
    f.append([])
    debuts = []
    for magasin in range(1, 4):
        f.append(["Date", "Ventes (EUR)"])
        debuts.append(f.max_row + 1)
        for jour in range(1, 31):
            f.append([datetime(2026, 11, jour), magasin * 100 + jour])
        f.append([])
    f.append(["Magasin", "Total"])
    premiere_ligne_des_totaux = f.max_row + 1
    for n, debut in enumerate(debuts, start=1):
        # Décalé : le modèle suppose 31 lignes par relevé au lieu de 32.
        d = 4 + (n - 1) * 31 if decale else debut
        f.append([f"Magasin {n:02d}", f"=SUM(B{d}:B{d + 29})"])
    fin = f.max_row
    f.append(["Total général", f"=SUM(B{premiere_ligne_des_totaux - 30}:B{premiere_ligne_des_totaux - 1})" if decale
              else f"=SUM(B{premiere_ligne_des_totaux}:B{fin})"])
    chemin = tmp_path / f"releves-{'decale' if decale else 'juste'}.xlsx"
    wb.save(chemin)
    return chemin


def test_des_plages_decalees_d_une_ligne_sont_dites_fausses(tmp_path):
    erreurs = verifier_classeur(_releves_colles(tmp_path, decale=True))
    texte = "\n".join(erreurs)
    assert "Données!B101 =SUM(B35:B64) additionne une plage décalée" in texte, texte
    assert "« Ventes (EUR) » (B35) et laisse B65" in texte
    assert "Données!B103 " in texte  # le total général additionne la fin du dernier relevé
    assert "Données!B100 " not in texte  # le premier relevé est juste


def test_des_releves_colles_bien_comptes_passent(tmp_path):
    assert verifier_classeur(_releves_colles(tmp_path, decale=False)) == []


def test_une_somme_qui_commence_sur_son_en_tete_reste_juste(tmp_path):
    wb = openpyxl.Workbook()
    f = wb.active
    f.append(["Ventes"])
    for v in (10, 20, 30, 40):
        f.append([v])
    f["C1"] = "=SUM(A1:A5)"       # prend l'en-tête, ne coupe rien
    f["C2"] = "=SUM(A2:A3)"       # sous-total voulu, sans en-tête
    chemin = tmp_path / "entete.xlsx"
    wb.save(chemin)
    assert verifier_classeur(chemin) == []
