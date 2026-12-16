"""0.92 (défauts du 14/12, point 7) : le repli ne se fait plus en silence.

Avant : « Pas de bloc Python détecté, fallback vers parser legacy » au
journal, puis « Document XLSX créé : … » à l'écran, pour un classeur sans
aucun graphique alors que la demande en voulait. Le reçu dit maintenant ce
qui manque (graphiques, onglets, formules) ; il est aussi ce que le modèle
relit au tour suivant.

Données inventées : une action fictive, des cours fabriqués.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from app.services import workspace_tools
from app.services.skills import code_executor
from app.services.skills.base import SkillParams
from app.services.skills.code_executor import CodeExecutionError
from app.services.skills.registry import SkillsRegistry
from app.services.skills.xlsx_generator import XlsxSkill

from tests.test_092_xlsx_graphiques_reels import serie_de_cours

CODE_AVEC_GRAPHIQUES = '''```python
from openpyxl import Workbook
from openpyxl.chart import LineChart, BarChart, Reference
wb = Workbook()
ws = wb.active
ws.title = "Données"
ws["C3"] = "=AVERAGE(B2:B6)"
courbe = LineChart()
courbe.title = "Cours"
barres = BarChart()
ws2 = wb.create_sheet("Graphiques")
ws2.add_chart(courbe, "A1")
ws2.add_chart(barres, "A20")
wb.save(output_path)
```

## Données
| Jour | Cours |
|---|---|
| 1 | 41 |
| 2 | 42.5 |
| 3 | 40.8 |
'''


@pytest.fixture
def registre(tmp_path, monkeypatch):
    """Un registre neuf qui écrit dans le dossier de l'essai."""
    from app.services import skills as module_skills

    registre = SkillsRegistry()
    registre._output_dir = tmp_path
    registre.register(XlsxSkill(tmp_path))
    monkeypatch.setattr(module_skills, "get_skills_registry", lambda: registre)
    return registre


@pytest.mark.asyncio
async def test_le_recu_dit_qu_aucun_graphique_n_a_pu_etre_pose(registre):
    message = await workspace_tools._generate_document(
        {
            "format": "xlsx",
            "title": "Action fictive",
            "content": serie_de_cours(64, remplis=2),
            "_graphiques_demandes": True,
        },
        None,
    )
    ecran = workspace_tools.texte_du_document_pour_l_ecran(message)
    assert ecran.startswith("Document XLSX créé : ")
    assert "À savoir : " in ecran
    assert "aucun graphique" in ecran
    assert "2 valeurs sur 64 lignes" in ecran
    # La consigne écrite pour le modèle ne s'affiche pas.
    assert "ne fournis aucun lien" not in ecran and "genere" not in ecran


@pytest.mark.asyncio
async def test_un_classeur_complet_garde_son_recu_court(registre):
    message = await workspace_tools._generate_document(
        {
            "format": "xlsx",
            "title": "Action fictive",
            "content": serie_de_cours(60),
            "_graphiques_demandes": True,
        },
        None,
    )
    ecran = workspace_tools.texte_du_document_pour_l_ecran(message)
    assert "À savoir" not in ecran
    nom = ecran.removeprefix("Document XLSX créé : ").removesuffix(".")
    with zipfile.ZipFile(Path(registre.output_dir) / nom) as archive:
        assert any(n.startswith("xl/charts/chart") for n in archive.namelist())


@pytest.mark.asyncio
async def test_le_repli_apres_un_code_en_echec_dit_ce_que_le_code_prevoyait(tmp_path, monkeypatch):
    async def echec(*_a, **_k):
        raise CodeExecutionError("Timeout : l'exécution a dépassé 30s")

    monkeypatch.setattr(code_executor, "execute_sandboxed", echec)
    resultat = await XlsxSkill(tmp_path).execute(
        SkillParams(title="Action fictive", content=CODE_AVEC_GRAPHIQUES)
    )
    assert resultat.gabarit_standard is True
    avis = resultat.avertissement or ""
    assert "n'a pas pu s'exécuter" in avis
    assert "aucun des 2 graphiques prévus" in avis
    assert "« Graphiques »" in avis
    assert "aucune formule" in avis


@pytest.mark.asyncio
async def test_sans_rien_d_attendu_le_repli_des_tableaux_ne_dit_rien(tmp_path):
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(
        title="Ventes", content="| Produit | Ventes |\n|---|---|\n| Stylo | 120 |\n| Cahier | 80 |\n",
    ))
    assert resultat.avertissement is None


@pytest.mark.asyncio
async def test_le_cas_du_14_12_rejoue_dit_pourquoi_le_graphique_manque(tmp_path):
    """64 dates, 2 cours, un graphique demandé : aucun graphique, et la raison."""
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(
        title="Action fictive", content=serie_de_cours(64, remplis=2),
        metadata={"_graphiques_demandes": True},
    ))
    avis = resultat.avertissement or ""
    assert avis.startswith("Ce qui manque : aucun graphique (")
    assert "« Cours (€) » : 2 valeurs sur 64 lignes" in avis
