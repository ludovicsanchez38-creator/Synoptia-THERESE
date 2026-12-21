"""0.93 : un classeur qu'on peut montrer et imprimer.

Banc du 21/12 : chiffres justes, feuille brute. Devis de huit colonnes sur
trois pages, 52,2191780821918 en entier, total invisible, « Fruits et légumes »
coupé en deux au « et » (la courbe demandée ne se posait jamais).
"""
import copy
from pathlib import Path

import pytest
from app.services.skills.apercu_classeur import NOTE_DES_SAISIES
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import demande_lue
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook
from openpyxl.chart import LineChart, PieChart

DEVIS = """## Devis
| Désignation | Quantité | Unité | Prix unitaire HT (€) | Total HT (€) |
|---|---|---|---|---|
| Terre végétale | 12 | m³ | 48 | =B2*D2 |
| Gazon | 85 | m² | 9.5 | =B3*D3 |
| Total HT | | | | =SUM(E2:E3) |
"""
VENTES = """## Ventes
| Mois | Fruits et légumes | Fromages | Épicerie sèche | Total |
|---|---|---|---|---|
| Janvier | 4200 | 2850 | 3100 | =SUM(B2:D2) |
| Février | 3950 | 3020 | 2980 | =SUM(B3:D3) |
| Mars | 4610 | 3140 | 3260 | =SUM(B4:D4) |
| Total | =SUM(B2:B4) | =SUM(C2:C4) | =SUM(D2:D4) | =SUM(E2:E4) |

Graphique : courbe ; X = Mois ; Y = Fruits et légumes, Fromages, Épicerie sèche
Graphique : secteurs ; X = Famille ; Y = Total famille (ligne 5, colonnes B à D)
"""


async def _classeur(tmp_path: Path, contenu: str, demande: str = "", titre: str = "Classeur"):
    resultat = await XlsxSkill(output_dir=tmp_path).execute(
        SkillParams(title=titre, content=contenu, metadata=demande_lue([demande], "xlsx")))
    return resultat, load_workbook(resultat.file_path)


def _cellule(ws, texte):
    return next(c for rangee in ws.iter_rows() for c in rangee if c.value == texte)


@pytest.mark.asyncio
async def test_la_feuille_s_imprime_sur_une_page_a4(tmp_path):
    _, wb = await _classeur(tmp_path, DEVIS)
    ws = wb.active
    assert ws.page_setup.paperSize == 9
    assert ws.sheet_properties.pageSetUpPr.fitToPage and ws.page_setup.fitToWidth == 1 and ws.page_setup.fitToHeight == 1
    long = DEVIS + "\n## Suite\n| Poste | Montant |\n|---|---|\n" + "\n".join(f"| P{i} | {i} |" for i in range(1, 80))
    _, wb = await _classeur(tmp_path, long)
    assert wb["Suite"].page_setup.fitToHeight == 0 and wb["Suite"].print_title_rows, "l'en-tête se répète"


@pytest.mark.asyncio
async def test_les_couleurs_demandees_habillent_le_classeur(tmp_path):
    _, wb = await _classeur(tmp_path, DEVIS, "un excel aux couleurs du salon : bordeaux et gris")
    ws = wb.active
    entete = _cellule(ws, "Désignation")
    assert entete.fill.fgColor.rgb.endswith("6E1B2E") and entete.font.color.rgb.endswith("FFFFFF")
    assert ws["A1"].font.color.rgb.endswith("6E1B2E")


@pytest.mark.asyncio
async def test_le_total_et_les_cases_a_modifier_se_voient(tmp_path):
    _, wb = await _classeur(tmp_path, DEVIS)
    ws = wb.active
    total = _cellule(ws, "Total HT")
    assert total.font.bold and total.fill.fill_type == "solid" and total.border.top.style == "medium"
    terre = _cellule(ws, "Terre végétale").row
    quantite, prix, montant = (ws.cell(row=terre, column=c) for c in (2, 4, 5))
    assert quantite.fill.fgColor.rgb.endswith("FFF8E1") and prix.fill.fgColor.rgb.endswith("FFF8E1")
    assert montant.fill.fill_type is None, "une formule n'est pas une case à remplir"
    assert _cellule(ws, NOTE_DES_SAISIES).row > total.row


@pytest.mark.asyncio
async def test_une_simple_liste_n_annonce_pas_de_case_a_modifier(tmp_path):
    _, wb = await _classeur(tmp_path, "## Liste\n| Nom | Ventes |\n|---|---|\n| A | 1200 |\n| B | 3400 |\n| Total | =SUM(B2:B3) |")
    assert not any(c.value == NOTE_DES_SAISIES for rangee in wb.active.iter_rows() for c in rangee)


@pytest.mark.asyncio
async def test_les_nombres_se_lisent(tmp_path):
    contenu = (
        "## Bilan\n| Indicateur | Valeur | Année |\n|---|---|---|\n| Nuits | 572 | 2027 |\n| Ventes | 48603 | 2027 |\n"
        "| Prix moyen | =B3/B2 | 2027 |\n| Taux d'occupation | =B2/1095 | 2027 |\n")
    _, wb = await _classeur(tmp_path, contenu)
    ws = wb.active
    formats = {str(ws.cell(row=r, column=1).value): ws.cell(row=r, column=2).number_format for r in range(4, 8)}
    assert formats["Ventes"] == "#,##0" and formats["Prix moyen"] == "#,##0.00" and formats["Taux d'occupation"] == "0.0%"
    assert ws.cell(row=4, column=3).number_format == "General", "une année n'a pas de séparateur de milliers"


@pytest.mark.asyncio
async def test_l_habillage_ne_change_ni_valeur_ni_formule(tmp_path, monkeypatch):
    from app.services.skills import xlsx_generator

    _, habille = await _classeur(tmp_path, DEVIS + VENTES)
    monkeypatch.setattr(xlsx_generator, "habiller", lambda *a, **k: None)
    _, brut = await _classeur(tmp_path, DEVIS + VENTES)
    for ws in brut.worksheets:
        for rangee in ws.iter_rows():
            for cellule in rangee:
                if cellule.value is not None:
                    assert habille[ws.title][cellule.coordinate].value == cellule.value


@pytest.mark.asyncio
async def test_un_habillage_en_panne_ne_perd_pas_le_classeur(tmp_path, monkeypatch):
    from app.services.skills import xlsx_generator

    def panne(*_a, **_k):
        raise RuntimeError("panne")

    monkeypatch.setattr(xlsx_generator, "habiller", panne)
    _, wb = await _classeur(tmp_path, DEVIS)
    assert _cellule(wb.active, "Terre végétale")


@pytest.mark.asyncio
async def test_les_deux_graphiques_demandes_se_posent(tmp_path):
    resultat, wb = await _classeur(tmp_path, VENTES, "une courbe et un camembert")
    ws = wb.active
    courbe = next(g for g in ws._charts if isinstance(g, LineChart))
    camembert = next(g for g in ws._charts if isinstance(g, PieChart))
    assert len(courbe.series) == 3, "« Fruits et légumes » est une seule colonne"
    couleurs = [str(getattr(s.graphicalProperties.line.solidFill.srgbClr, "val", s.graphicalProperties.line.solidFill.srgbClr))
                for s in courbe.series]
    assert len(set(couleurs)) == 3, couleurs
    # Les parts se lisent sur la ligne de total, sans le total général.
    assert camembert.series[0].val.numRef.f.replace("$", "").endswith("B7:D7")
    assert resultat.avertissement is None


def test_deux_colonnes_reliees_par_et_restent_deux_colonnes():
    from app.services.skills.graphiques_classeur import _noms_de_colonnes

    entetes = {1: "Date", 2: "Cours", 3: "Volume", 4: "Fruits et légumes"}
    assert _noms_de_colonnes(copy.copy(entetes), ["Cours et Volume"]) == ["Cours", "Volume"]
    assert _noms_de_colonnes(entetes, ["Fruits et légumes et Cours"]) == ["Fruits et légumes", "Cours"]


@pytest.mark.asyncio
async def test_le_graphique_d_un_tableau_large_se_pose_dessous(tmp_path):
    colonnes = [f"Poste de dépense {i} (€)" for i in range(1, 11)]
    contenu = "\n".join([
        "## Mensuel", "| Mois | " + " | ".join(colonnes) + " |", "|---" * 11 + "|",
        *("| " + " | ".join([mois, *(str(1000 * i) for i in range(1, 11))]) + " |" for mois in ("Janvier", "Février", "Mars")),
        "", "Graphique : barres ; X = Mois ; Y = Poste de dépense 1 (€)"])
    _, wb = await _classeur(tmp_path, contenu)
    ancre = wb.active._charts[0].anchor._from
    assert ancre.col == 0 and ancre.row > 6


@pytest.mark.asyncio
async def test_un_planning_vide_montre_ses_cases_a_remplir(tmp_path):
    contenu = ("## Planning\n| Salarié | Début | Fin | Heures |\n|---|---|---|---|\n"
               '| [Salarié 1] | | | =IF(OR(B2="",C2=""),0,C2-B2) |\n| [Salarié 2] | | | =IF(OR(B3="",C3=""),0,C3-B3) |\n'
               "| Total | | | =SUM(D2:D3) |")
    _, wb = await _classeur(tmp_path, contenu)
    ws = wb.active
    ligne = _cellule(ws, "[Salarié 1]").row
    assert all(ws.cell(row=ligne, column=c).fill.fgColor.rgb.endswith("FFF8E1") for c in (2, 3))
    total = _cellule(ws, "Total").row
    assert not ws.cell(row=total, column=2).fill.fgColor.rgb.endswith("FFF8E1")


STOCK = """| Vin | Quantité | Seuil | Statut |
| --- | ---: | ---: | ---: |
| Bandol | 24 | 12 | =IF(B2<=C2,"À recommander","Pas d'alerte") |
| Cassis | 9 | 12 | =IF(B3<=C3,"À recommander","Pas d'alerte") |
"""


async def test_ce_qui_appelle_un_geste_se_voit(tmp_path):
    """Vu le 21/12 : « voir tout de suite ce qu'il faut recommander » ne donnait qu'un mot, collé à droite."""
    ws = (await _classeur(tmp_path, STOCK, "suivre mon stock"))[1].worksheets[0]
    regles = [(str(plage.sqref), regle.formula) for plage in ws.conditional_formatting for regle in plage.rules]
    assert len(regles) == 1 and regles[0][1] == ['"À recommander"'], regles
    statut = _cellule(ws, "Statut")
    dessous = ws.cell(row=statut.row + 1, column=statut.column)
    assert dessous.alignment.horizontal == statut.alignment.horizontal == "left"


async def test_une_part_du_chiffre_d_affaires_est_un_pourcentage(tmp_path):
    """Vu le 21/12 : « Part du CA » affichait 0,44 €."""
    contenu = ("| Famille | Total 6 mois (€) | Part du CA |\n| --- | ---: | ---: |\n| Fruits | 31210 | =B2/B$4 |\n"
               "| Fromages | 19790 | =B3/B$4 |\n| Total | =SUM(B2:B3) | =SUM(C2:C3) |\n")
    ws = (await _classeur(tmp_path, contenu, "mes ventes"))[1].worksheets[0]
    entete = _cellule(ws, "Part du CA")
    formats = {ws.cell(row=entete.row + i, column=entete.column).number_format for i in (1, 2)}
    assert all("%" in f and "€" not in f for f in formats), formats


async def test_un_planning_vide_laisse_la_place_d_ecrire(tmp_path):
    jours = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi"]
    contenu = (f"| Salarié | {' | '.join(jours)} |\n|{' --- |' * 6}\n" + "".join(f"| Salarié {i} |{'  |' * 5}\n" for i in (1, 2)))
    ws = (await _classeur(tmp_path, contenu, "un planning"))[1].worksheets[0]
    assert ws.row_dimensions[_cellule(ws, "Salarié 1").row].height >= 30


async def test_un_recapitulatif_court_garde_la_largeur_du_tableau(tmp_path):
    contenu = ("| Poste | HT (€) | TVA (€) | TTC (€) |\n| --- | ---: | ---: | ---: |\n| Terre | 576 | 115.2 | 691.2 |\n\n"
               "| Total HT | 576 | | |\n| --- | ---: | ---: | ---: |\n| TVA 20 % | | 115.2 | |\n| Total TTC | | | 691.2 |\n")
    ws = (await _classeur(tmp_path, contenu, "mon devis"))[1].worksheets[0]
    ttc = _cellule(ws, "Total TTC").row
    assert {ws.cell(row=ttc, column=c).fill.fgColor.rgb for c in (1, 4)} == {ws.cell(row=ttc, column=1).fill.fgColor.rgb}


ANNUEL = """## Mensuel
| Mois | Ventes (€) | Occupation |
| --- | ---: | ---: |
| Janvier | 1000 | 30 % |
| Février | 3000 | 50 % |
| Total | =SUM(B2:B3) | =B4/10000 |

## Annuel
| Poste | Valeur | Détail |
| --- | ---: | --- |
| Occupation | =Mensuel!C4 | moyenne |
| Ventes (€) | =Mensuel!B4 | total |
| Crédit (€) | 1200 | douze mensualités |
| Énergie (€) | 300 | |
| Assurance (€) | 100 | |
| Charges fixes (€) | =SUM({c}:{e}) | |
| Linge (€) | 50 | |
| Total charges (€) | ={f}+{g} | |
| Résultat (€) | ={b}-{h} | |
| Marge | ={i}/{b} | |
| Résultat moyen par mois (€) | ={i}/12 | |

Graphique : secteurs ; X = Poste ; Y = Valeur
"""


async def _annuel(tmp_path, premiere_ligne: int):
    """Les mêmes formules, comptées avec (2) ou sans (1) la ligne d'en-tête."""
    noms = {lettre: f"B{premiere_ligne + rang}" for rang, lettre in enumerate("abcdefghi")}
    wb = (await _classeur(tmp_path, ANNUEL.format(**noms), "mon prévisionnel"))[1]
    ws = wb["Annuel"]
    return ws, {str(c.value): ws.cell(row=c.row, column=2).value for rangee in ws.iter_rows(max_col=1) for c in rangee if c.value}


async def test_des_formules_qui_oublient_l_en_tete_sont_rendues_justes(tmp_path):
    """Vu le 21/12 (Kimi) : 75 033 € de charges dans l'onglet annuel pour 32 720 € dans l'onglet mensuel."""
    _, juste = await _annuel(tmp_path / "a", 2)
    ws, oublie = await _annuel(tmp_path / "b", 1)
    assert oublie == juste
    credit = _cellule(ws, "Crédit (€)").row
    assert juste["Charges fixes (€)"] == f"=SUM(B{credit}:B{credit + 2})"


async def test_un_taux_recopie_reste_un_taux_et_un_camembert_ne_melange_pas_les_unites(tmp_path):
    ws, _ = await _annuel(tmp_path, 2)
    for poste in ("Occupation", "Marge"):
        assert "%" in ws.cell(row=_cellule(ws, poste).row, column=2).number_format, poste
    assert "%" not in ws.cell(row=_cellule(ws, "Résultat moyen par mois (€)").row, column=2).number_format
    assert not ws._charts


async def test_les_totaux_d_un_planning_gardent_une_ligne_ordinaire(tmp_path):
    contenu = ("| Salarié | Jour | Début | Fin | Total (h) |\n| --- | --- | ---: | ---: | ---: |\n"
               "| Salarié 1 | Lundi | | | =IF(OR(C2=\"\",D2=\"\"),0,D2-C2) |\n| Total général | | | | =SUM(E2:E2) |\n")
    ws = (await _classeur(tmp_path, contenu, "un planning"))[1].worksheets[0]
    assert ws.row_dimensions[_cellule(ws, "Total général").row].height < 25


async def test_une_colonne_de_taux_finit_par_un_taux(tmp_path):
    contenu = ("| Mois | Nuits | Libres | Occupation |\n| --- | ---: | ---: | ---: |\n| Janvier | 27 | 90 | 30 % |\n| Février | 25 | 84 | 30 % |\n"
               "| Mars | 27 | 90 | 30 % |\n| Total | =SUM(B2:B4) | =SUM(C2:C4) | =B5/C5 |\n")
    ws = (await _classeur(tmp_path, contenu, "occupation"))[1].worksheets[0]
    assert "%" in ws.cell(row=_cellule(ws, "Total").row, column=4).number_format


async def test_un_total_ne_part_pas_de_la_ligne_vide(tmp_path):
    """Vu le 21/12 (planning, Large) : « Total semaine » prenait la ligne vide et oubliait le salarié 3."""
    contenu = ("| Salarié | Heures |\n| --- | ---: |\n| Salarié 1 | 7 |\n| Salarié 2 | 6 |\n| Salarié 3 | 5 |\n\n"
               "| Total Salarié 1 | =B2 |\n| Total Salarié 2 | =B3 |\n| Total Salarié 3 | =B4 |\n| Total semaine | =SUM(B5:B7) |\n")
    ws = (await _classeur(tmp_path, contenu, "un planning"))[1].worksheets[0]
    premier = _cellule(ws, "Total Salarié 1").row
    assert ws.cell(row=_cellule(ws, "Total semaine").row, column=2).value == f"=SUM(B{premier}:B{premier + 2})"


async def test_une_reponse_composee_se_voit_aussi(tmp_path):
    contenu = ("| Vin | Stock | Seuil | Statut |\n| --- | ---: | ---: | ---: |\n"
               "| Bandol | 24 | 12 | =IF(B2<C2,\"Recommander \"&(C2-B2)&\" bouteilles\",\"OK\") |\n"
               "| Cassis | 9 | 12 | =IF(B3<C3,\"Recommander \"&(C3-B3)&\" bouteilles\",\"OK\") |\n")
    ws = (await _classeur(tmp_path, contenu, "mon stock"))[1].worksheets[0]
    formules = [regle.formula[0] for plage in ws.conditional_formatting for regle in plage.rules]
    assert len(formules) == 1 and "SEARCH(\"Recommander\"" in formules[0]
    colonne = _cellule(ws, "Statut")
    assert {ws.cell(row=colonne.row + i, column=4).alignment.horizontal for i in (0, 1, 2)} == {"left"}
