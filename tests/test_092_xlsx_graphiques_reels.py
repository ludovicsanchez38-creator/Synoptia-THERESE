"""0.92 (défauts du 14/12, point 7, « graphiques réels ») : une demande de
graphique produit un vrai graphique dans le classeur, sur des cellules
remplies.

Avant : « un Excel avec des graphiques » partait par les tableaux Markdown
(la voie que l'outil `generate_document` demande pour un classeur). Cette
voie ne savait poser aucun graphique : le fichier n'avait ni `xl/charts/`
ni `xl/drawings/`, et le reçu disait « Document XLSX créé ».

Chaque essai rouvre le fichier produit. Données inventées : une action
fictive, soixante cours fabriqués.
"""

from __future__ import annotations

import datetime
import zipfile
from pathlib import Path

import pytest
from app.services.skills.apercu_classeur import poser_apercu_du_classeur
from app.services.skills.base import SkillParams
from app.services.skills.graphiques_classeur import extraire_consignes, graphiques_demandes
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook
from openpyxl.chart import BarChart, LineChart


def serie_de_cours(n: int = 60, remplis: int | None = None) -> str:
    """Date | Cours | Moyenne mobile 5 j, cours fabriqués, moyenne en formule."""
    remplis = n if remplis is None else remplis
    jour = datetime.date(2031, 3, 3)
    lignes = ["| Date | Cours (€) | Moyenne mobile 5 j |", "|---|---|---|"]
    for i in range(n):
        ligne = i + 2
        cours = f"{80 + (i * 7) % 13 + i * 0.25:.2f}" if i < remplis else ""
        moyenne = f'=IFERROR(AVERAGE(B{ligne - 4}:B{ligne}),"")' if i >= 4 else ""
        lignes.append(f"| {jour.strftime('%d/%m/%Y')} | {cours} | {moyenne} |")
        jour += datetime.timedelta(days=1)
    return "\n".join(lignes)


def _graphiques_de_l_archive(chemin: Path) -> list[str]:
    with zipfile.ZipFile(chemin) as archive:
        return [nom for nom in archive.namelist() if nom.startswith("xl/charts/chart")]


async def _creer(tmp_path: Path, contenu: str, **metadata) -> Path:
    resultat = await XlsxSkill(tmp_path).execute(
        SkillParams(title="Action fictive", content=contenu, metadata=metadata)
    )
    return Path(resultat.file_path)


@pytest.mark.asyncio
async def test_soixante_cours_une_courbe_et_une_moyenne_mobile(tmp_path):
    contenu = serie_de_cours() + "\n\nGraphique : courbe ; X = Date ; Y = Cours, Moyenne mobile ; titre = Cours de clôture\n"
    chemin = await _creer(tmp_path, contenu)

    assert len(_graphiques_de_l_archive(chemin)) == 1
    wb = load_workbook(chemin)
    ws = wb.active
    assert ws is not None
    graphiques = ws._charts
    assert len(graphiques) == 1 and isinstance(graphiques[0], LineChart)
    references = [serie.val.numRef.f for serie in graphiques[0].series]
    assert len(references) == 2
    # Les séries visent les 60 lignes du tableau, pas une ligne de plus.
    entete = next(c.row for c in ws["A"] if c.value == "Date")
    assert references[0].endswith(f"$B${entete + 1}:$B${entete + 60}")
    assert references[1].endswith(f"$C${entete + 1}:$C${entete + 60}")
    # Sur des cellules remplies : les 60 cours sont des nombres.
    cours = [ws.cell(row=entete + i, column=2).value for i in range(1, 61)]
    assert all(isinstance(v, (int, float)) for v in cours)
    # La ligne de consigne n'est pas restée dans le tableau.
    assert not any(
        isinstance(c.value, str) and c.value.startswith("Graphique")
        for rangee in ws.iter_rows() for c in rangee
    )


@pytest.mark.asyncio
async def test_la_demande_d_un_graphique_suffit_sans_consigne_du_modele(tmp_path):
    chemin = await _creer(tmp_path, serie_de_cours(), _graphiques_demandes=True)
    wb = load_workbook(chemin)
    graphiques = wb.active._charts  # type: ignore[union-attr]
    assert len(graphiques) == 1
    # Des dates en abscisse : une courbe ; le cours et sa moyenne en séries.
    assert isinstance(graphiques[0], LineChart)
    assert len(graphiques[0].series) == 2


@pytest.mark.asyncio
async def test_sans_demande_ni_consigne_aucun_graphique_n_est_ajoute(tmp_path):
    chemin = await _creer(tmp_path, serie_de_cours())
    assert _graphiques_de_l_archive(chemin) == []


@pytest.mark.asyncio
async def test_des_barres_pour_des_categories(tmp_path):
    contenu = (
        "| Produit | Ventes |\n|---|---|\n| Stylo | 120 |\n| Cahier | 80 |\n| Gomme | 45 |\n"
        "| Total | =SUM(B2:B4) |\n\nGraphique : barres des ventes\n"
    )
    chemin = await _creer(tmp_path, contenu)
    wb = load_workbook(chemin)
    ws = wb.active
    (graphique,) = ws._charts  # type: ignore[union-attr]
    assert isinstance(graphique, BarChart)
    # La ligne Total n'entre pas dans le graphique.
    entete = next(c.row for c in ws["A"] if c.value == "Produit")  # type: ignore[index]
    assert graphique.series[0].val.numRef.f.endswith(f"$B${entete + 1}:$B${entete + 3}")


@pytest.mark.asyncio
async def test_pas_de_graphique_sur_une_serie_presque_vide(tmp_path):
    """Le cas du 14/12 rejoué : 64 dates, 2 cours, un graphique demandé."""
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(
        title="Action fictive", content=serie_de_cours(64, remplis=2),
        metadata={"_graphiques_demandes": True},
    ))
    assert _graphiques_de_l_archive(Path(resultat.file_path)) == []
    assert "pas de graphique pour « Cours (€) » : 2 valeurs sur 64 lignes" in resultat.constats_graphiques


@pytest.mark.parametrize("demande,attendu", [
    ("Fais-moi un Excel avec des graphiques sur le dernier trimestre", True),
    ("un classeur avec une courbe du cours", True),
    ("ajoute un histogramme des ventes", True),
    ("un tableau des fournisseurs de ma charte graphique", False),
    ("liste les dépenses du mois dans un Excel", False),
])
def test_la_demande_d_un_graphique_est_reconnue(demande, attendu):
    assert graphiques_demandes(demande) is attendu


def test_la_carte_porte_la_demande_de_graphique():
    arguments = {"format": "xlsx", "title": "Cours", "content": serie_de_cours(10)}
    poser_apercu_du_classeur(arguments, demande="un Excel avec des graphiques")
    assert arguments["_graphiques_demandes"] is True
    poser_apercu_du_classeur(arguments, demande="un Excel simple")
    assert "_graphiques_demandes" not in arguments


def test_la_consigne_se_lit_en_gras_et_numerotee():
    contenu, consignes = extraire_consignes("| A | B |\n|---|---|\n| 1 | 2 |\n\n**Graphique 1 :** secteurs ; Y = B\n")
    assert "Graphique" not in contenu
    assert consignes[0].genre == "secteurs" and consignes[0].y == ["B"]


@pytest.mark.asyncio
async def test_un_tiret_a_la_place_d_une_valeur_fait_un_trou_pas_un_zero(tmp_path):
    """Essai réel du 16/12 (Qwen 3.8) : « — » sur les premières lignes de la
    moyenne mobile était tracé comme 0 par le tableur, la courbe tombait."""
    contenu = serie_de_cours(20).replace("|  |\n", "| — |\n")
    assert "| — |" in contenu
    contenu += "\n\nGraphique : courbe ; X = Date ; Y = Moyenne mobile\n"
    chemin = await _creer(tmp_path, contenu)
    wb = load_workbook(chemin)
    ws = wb.active
    assert len(ws._charts) == 1  # type: ignore[union-attr]
    entete = next(c.row for c in ws["A"] if c.value == "Date")  # type: ignore[index]
    debut = [ws.cell(row=entete + i, column=3).value for i in range(1, 5)]  # type: ignore[union-attr]
    assert debut == [None, None, None, None]
