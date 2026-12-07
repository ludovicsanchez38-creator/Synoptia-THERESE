"""0.91, point 17 duodecies : les classeurs faux des testeurs du 06/12.

Relu dans les fichiers de la campagne (`/data/campagne-personas-0901/`) :
- Karim (plan de charge) : toutes les formules visent deux lignes trop
  haut, le TJM « 750 » est un texte ; LibreOffice calcule 0 jour pour un
  client, un CA de 0 € et des taux à #DIV/0!.
- Hélène (suivi des devis) : `=SOMME(B2:B6)` et
  `=NB.SI(D2:D6;"Accepté")/NBVAL(D2:D6)`, donc #NOM? ; avec un second
  tableau sans titre, ses formules partaient sur un autre onglet.
- Syn (pipe) : « 50% » laissé en texte.
Le modèle numérote ses tableaux Markdown comme s'ils commençaient en
ligne 1 ; le classeur pose un titre et une ligne vide au-dessus.

Chaque test ouvre le fichier réellement écrit. Quand LibreOffice est
installé, le classeur est recalculé et les totaux sont lus.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.code_executor import LivrableFaux
from app.services.skills.formules_tableur import (
    FONCTIONS_FRANCAISES,
    decaler_lignes,
    lire_nombre,
    traduire_formule,
    verifier_classeur,
)
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

SOFFICE = shutil.which("soffice")
avec_libreoffice = pytest.mark.skipif(SOFFICE is None, reason="LibreOffice absent")

PLAN_DE_CHARGE_KARIM = """## Plan de charge 2027
| TJM HT | 750 |
|---|---|
| Base jours facturables par mois | 18 |
| Client | Janvier | Février | Mars | Avril | Mai | Juin | Total |
| Forges Rhodaniennes | 4 | 4 | 4 | 3 | 3 | 0 | =SUM(B4:G4) |
| Plasturgie de l'Ain | 2 | 3 | 3 | 2 | 2 | 2 | =SUM(B5:G5) |
| Mécanique Dauphinoise | 0 | 2 | 4 | 4 | 4 | 2 | =SUM(B6:G6) |
| Coop Laitière du Vercors | 3 | 3 | 2 | 2 | 1 | 1 | =SUM(B7:G7) |
| Total jours | =SUM(B4:B7) | =SUM(C4:C7) | =SUM(D4:D7) | =SUM(E4:E7) | =SUM(F4:F7) | =SUM(G4:G7) | =SUM(H4:H7) |
| CA mensuel HT | =B8*$B$1 | =C8*$B$1 | =D8*$B$1 | =E8*$B$1 | =F8*$B$1 | =G8*$B$1 | =SUM(B9:G9) |
| Taux d'occupation | =B8/$B$2 | =C8/$B$2 | =D8/$B$2 | =E8/$B$2 | =F8/$B$2 | =G8/$B$2 | =H8/($B$2*6) |
"""

SUIVI_DEVIS_HELENE = """## Suivi des devis T4 2026
| Client | Montant HT (€) | Date d'envoi | Statut | Relance prévue |
|---|---|---|---|---|
| Boulangerie Ferrand | 18400 | 07/10/2026 | En attente | 22/10/2026 |
| Mme Roussel | 9850 | 14/10/2026 | Accepté | |
| SCI Les Tilleuls | 22300 | 21/10/2026 | En attente | 05/11/2026 |
| M. et Mme Chabert | 3950 | 04/11/2026 | Refusé | |
| Cabinet médical Saint-Jean | 12600 | 18/11/2026 | En attente | 03/12/2026 |
| **Total HT** | =SOMME(B2:B6) | | | |
| **Taux de transformation** | =NB.SI(D2:D6;"Accepté")/NBVAL(D2:D6) | | | |
"""

# Version Synthetic : un second tableau, sans titre, qui lit le premier.
SUIVI_DEVIS_DEUX_TABLEAUX = """| Client | Montant HT | Statut |
|---|---|---|
| Boulangerie Ferrand | 18400 | En attente |
| Mme Roussel | 9850 | Accepté |
| SCI Les Tilleuls | 22300 | En attente |
| M. et Mme Chabert | 3950 | Refusé |
| Cabinet médical Saint-Jean | 12600 | En attente |

| Indicateur | Valeur |
|---|---|
| Total HT | =SUM(B2:B6) |
| Montant accepté HT | =SUMIF(C2:C6;"Accepté";B2:B6) |
| Taux de transformation (en montant) | =B10/B9 |
"""


async def _classeur(tmp_path: Path, titre: str, contenu: str) -> Path:
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title=titre, content=contenu))
    assert resultat.file_path.exists()
    return Path(resultat.file_path)


def _formules(chemin: Path) -> dict[str, str]:
    classeur = load_workbook(chemin)
    return {
        f"{ws.title}!{c.coordinate}": c.value
        for ws in classeur.worksheets
        for ligne in ws.iter_rows()
        for c in ligne
        if c.data_type == "f"
    }


def _recalculer(chemin: Path, dossier: Path):
    """Recalcule avec LibreOffice et rend le classeur en valeurs."""
    sortie = dossier / "recalcul"
    sortie.mkdir(exist_ok=True)
    profil = dossier / "profil-lo"
    subprocess.run(
        [
            "nice", "-n", "19", SOFFICE, f"-env:UserInstallation=file://{profil}",
            "--headless", "--calc", "--convert-to", "xlsx", "--outdir", str(sortie), str(chemin),
        ],
        check=True, capture_output=True, timeout=120,
    )
    return load_workbook(sortie / chemin.name, data_only=True)


# --- Formules recalées -------------------------------------------------------


@pytest.mark.asyncio
async def test_plan_de_charge_les_formules_visent_les_bonnes_lignes(tmp_path: Path):
    chemin = await _classeur(tmp_path, "Plan de charge 2027", PLAN_DE_CHARGE_KARIM)
    ws = load_workbook(chemin).active

    # Titre en ligne 1, ligne vide, puis le tableau du modèle à partir de la 3.
    assert ws["A3"].value == "TJM HT"
    assert ws["B3"].value == 750  # plus un texte
    assert ws["A6"].value == "Forges Rhodaniennes"
    assert ws["H6"].value == "=SUM(B6:G6)"
    assert ws["B10"].value == "=SUM(B6:B9)"
    assert ws["B11"].value == "=B10*$B$3"
    assert ws["B12"].value == "=B10/$B$4"
    assert ws["H12"].value == "=H10/($B$4*6)"
    assert verifier_classeur(chemin) == []


@avec_libreoffice
@pytest.mark.asyncio
async def test_plan_de_charge_recalcule_donne_les_totaux_de_karim(tmp_path: Path):
    """Attendu dans le rapport de Karim : 60 jours, 45 000 € HT, 55,6 %."""
    chemin = await _classeur(tmp_path, "Plan de charge 2027", PLAN_DE_CHARGE_KARIM)
    ws = _recalculer(chemin, tmp_path).active

    assert ws["H7"].value == 14  # Plasturgie de l'Ain, 0 avant
    assert ws["B10"].value == 9  # total de janvier, 24 avant
    assert ws["H10"].value == 60
    assert ws["H11"].value == 45000
    assert ws["H12"].value == pytest.approx(60 / 108)


@pytest.mark.asyncio
async def test_suivi_des_devis_sans_aucune_fonction_francaise(tmp_path: Path):
    chemin = await _classeur(tmp_path, "Suivi des devis", SUIVI_DEVIS_HELENE)
    formules = _formules(chemin)
    ws = load_workbook(chemin).active

    assert ws["B9"].value == "=SUM(B4:B8)"
    assert ws["B10"].value == '=COUNTIF(D4:D8,"Accepté")/COUNTA(D4:D8)'
    for formule in formules.values():
        assert ";" not in formule
        for nom in FONCTIONS_FRANCAISES:
            assert f"{nom}(" not in formule.upper().replace("_XLFN.", "")
    # Le gras Markdown est du gras, pas des astérisques.
    assert ws["A9"].value == "Total HT"
    assert ws["A9"].font.bold
    assert verifier_classeur(chemin) == []


@avec_libreoffice
@pytest.mark.asyncio
async def test_suivi_des_devis_recalcule(tmp_path: Path):
    chemin = await _classeur(tmp_path, "Suivi des devis", SUIVI_DEVIS_HELENE)
    ws = _recalculer(chemin, tmp_path).active

    assert ws["B9"].value == 67100
    assert ws["B10"].value == pytest.approx(0.2)


@pytest.mark.asyncio
async def test_un_second_tableau_sans_titre_reste_sur_la_meme_feuille(tmp_path: Path):
    chemin = await _classeur(tmp_path, "Suivi des devis", SUIVI_DEVIS_DEUX_TABLEAUX)
    classeur = load_workbook(chemin)
    assert len(classeur.worksheets) == 1
    ws = classeur.active

    # Premier tableau : en-tête en 3, données de 4 à 8 ; ligne vide en 9 ;
    # second tableau : en-tête en 10, « Total HT » en 11.
    assert ws["A10"].value == "Indicateur"
    assert ws["A10"].font.bold
    assert ws["B11"].value == "=SUM(B4:B8)"
    assert ws["B12"].value == '=SUMIF(C4:C8,"Accepté",B4:B8)'
    assert ws["B13"].value == "=B12/B11"
    assert verifier_classeur(chemin) == []


@pytest.mark.asyncio
async def test_des_formules_deja_ecrites_pour_la_feuille_ne_bougent_pas(tmp_path: Path):
    """Contrat des tests du chat (BUG-130) : un modèle qui a compté le titre."""
    contenu = (
        "## Scores\n| Modèle | Qualité | Coût | Score |\n| --- | --- | --- | --- |\n"
        "| Modèle A | 8 | 3 | =B4/C4 |\n| Modèle B | 7 | 2 | =B5/C5 |\n"
    )
    chemin = await _classeur(tmp_path, "Scores", contenu)
    ws = load_workbook(chemin)["Scores"]

    assert ws["D4"].value == "=B4/C4"
    assert ws["D5"].value == "=B5/C5"


# --- Nombres, tableaux tolérés, totaux figés ---------------------------------


@pytest.mark.asyncio
async def test_pourcentages_et_montants_sont_des_nombres(tmp_path: Path):
    contenu = (
        "| Client | Montant HT | Probabilité | Code postal |\n|---|---|---|---|\n"
        "| Atelier Lumen | 1 500 € | 50% | 04100 |\n"
        "| Cabinet Orée | 2490 | 12,5 % | 13001 |\n"
    )
    chemin = await _classeur(tmp_path, "Pipe", contenu)
    ws = load_workbook(chemin).active

    assert ws["B4"].value == 1500
    assert "€" in ws["B4"].number_format
    assert ws["C4"].value == 0.5
    assert ws["C4"].number_format == "0%"
    assert ws["C5"].value == pytest.approx(0.125)
    assert ws["D4"].value == "04100"


@pytest.mark.asyncio
async def test_un_tableau_sans_barre_en_debut_de_ligne_produit_un_classeur(tmp_path: Path):
    contenu = "Poste | Montant\n---|---\nAtelier | 1500\nDéplacement | 200\n"
    chemin = await _classeur(tmp_path, "Budget", contenu)
    ws = load_workbook(chemin).active

    assert ws["A3"].value == "Poste"
    assert ws["A4"].value == "Atelier"
    assert ws["B5"].value == 200


@pytest.mark.asyncio
async def test_un_total_egal_a_la_somme_devient_une_formule(tmp_path: Path):
    contenu = (
        "| Poste | Montant | Jours |\n|---|---|---|\n"
        "| Atelier | 1500 | 2 |\n| Déplacement | 200 | 1 |\n"
        "| **Total** | **1700** | 4 |\n"
    )
    chemin = await _classeur(tmp_path, "Budget", contenu)
    ws = load_workbook(chemin).active

    assert ws["B6"].value == "=SUM(B4:B5)"
    # 4 n'est pas la somme (3) : le chiffre du modèle reste, on n'invente rien.
    assert ws["C6"].value == 4


# --- Un classeur faux n'est jamais annoncé ----------------------------------


@pytest.mark.asyncio
async def test_un_classeur_qui_divise_par_une_cellule_vide_n_est_pas_livre(tmp_path: Path):
    contenu = (
        "| Poste | Montant | Part |\n|---|---|---|\n"
        "| Atelier | 1500 | =B2/B9 |\n| Déplacement | 200 | =B3/B9 |\n"
    )
    with pytest.raises(LivrableFaux) as refus:
        await XlsxSkill(tmp_path).execute(SkillParams(title="Budget", content=contenu))

    message = str(refus.value)
    assert "#DIV/0!" in message
    assert "C4" in message
    assert list(tmp_path.glob("*.xlsx")) == []


@pytest.mark.asyncio
async def test_une_fonction_inconnue_n_est_pas_livree(tmp_path: Path):
    contenu = "| Poste | Montant |\n|---|---|\n| Atelier | 1500 |\n| Total | =TOTALISER(B2:B2) |\n"
    with pytest.raises(LivrableFaux) as refus:
        await XlsxSkill(tmp_path).execute(SkillParams(title="Budget", content=contenu))

    assert "TOTALISER" in str(refus.value)
    assert list(tmp_path.glob("*.xlsx")) == []


@pytest.mark.asyncio
async def test_une_formule_dde_reste_un_texte(tmp_path: Path):
    contenu = "| Client | Note |\n|---|---|\n| Martin | =cmd\\|' /C calc'!A0 |\n| Durand | ok |\n"
    chemin = await _classeur(tmp_path, "Clients", contenu)
    ws = load_workbook(chemin).active

    assert all(c.data_type != "f" for ligne in ws.iter_rows() for c in ligne)
    assert ws["B4"].value == "=cmd|' /C calc'!A0"


def test_un_nom_inconnu_est_signale(tmp_path: Path):
    from openpyxl import Workbook

    chemin = tmp_path / "nom.xlsx"
    classeur = Workbook()
    classeur.active["A1"] = 3
    classeur.active["A2"] = "=Total*2"
    classeur.save(chemin)

    erreurs = verifier_classeur(chemin)
    assert len(erreurs) == 1
    assert "Total" in erreurs[0]


CODE_SOMME = """```python
from openpyxl import Workbook
wb = Workbook()
ws = wb.active
ws.title = "Budget"
ws["A1"] = "Poste"
ws["B1"] = "Montant"
ws["A2"] = "Atelier"
ws["B2"] = 1500
ws["A3"] = "Déplacement"
ws["B3"] = "200"
ws["A4"] = "Total"
ws["B4"] = "=SOMME(B2:B3)"
ws["C2"] = "50 %"
wb.save(output_path)
```"""

CODE_DIVISION = """```python
from openpyxl import Workbook
wb = Workbook()
ws = wb.active
ws["A1"] = "Poste"
ws["B1"] = "Montant"
ws["C1"] = "Part"
ws["A2"] = "Atelier"
ws["B2"] = 1500
ws["C2"] = "=B2/B10"
ws["A3"] = "Déplacement"
ws["B3"] = 200
ws["C3"] = "=B3/B10"
wb.save(output_path)
```"""


@pytest.fixture
def code_execute_ici(monkeypatch):
    """Le confinement Office n'existe pas sous Linux dans cette version : le
    chemin « code » ne tourne que sur macOS et Windows. On exécute ici le
    code du modèle comme le ferait le processus confiné."""

    async def _executer(code, output_path, title, format_type, nb_slides=10):
        exec(compile(code, "<modele>", "exec"), {"output_path": output_path, "title": title})

    monkeypatch.setattr(
        "app.services.skills.code_executor.execute_sandboxed", _executer
    )


@pytest.mark.asyncio
async def test_le_classeur_du_code_est_repare(tmp_path: Path, code_execute_ici):
    chemin = await _classeur(tmp_path, "Budget", CODE_SOMME)
    ws = load_workbook(chemin)["Budget"]

    assert ws["B4"].value == "=SUM(B2:B3)"
    assert ws["B3"].value == 200  # lu par la formule : un nombre, plus un texte
    assert ws["C2"].value == 0.5
    assert verifier_classeur(chemin) == []


@pytest.mark.asyncio
async def test_le_classeur_faux_du_code_n_est_pas_livre(tmp_path: Path, code_execute_ici):
    with pytest.raises(LivrableFaux) as refus:
        await XlsxSkill(tmp_path).execute(SkillParams(title="Budget", content=CODE_DIVISION))

    assert "C2" in str(refus.value)
    assert list(tmp_path.glob("*.xlsx")) == []


def test_le_refus_demande_de_corriger_les_formules():
    from app.services.workspace_tools import _message_de_refus

    texte = _message_de_refus(
        str(LivrableFaux(["Budget!C2 =B2/B10 donne #DIV/0! (division par une cellule vide ou nulle)"]))
    )
    assert "Budget!C2" in texte
    assert "Corrige" in texte
    assert "informations manquantes" not in texte


# --- Le module de formules seul ----------------------------------------------


@pytest.mark.parametrize(
    ("francais", "anglais"),
    [
        ("=SOMME(B2:B6)", "=SUM(B2:B6)"),
        ('=NB.SI(D2:D6;"Accepté")/NBVAL(D2:D6)', '=COUNTIF(D2:D6,"Accepté")/COUNTA(D2:D6)'),
        ("=C2*0,2", "=C2*0.2"),
        ('=SI(A1>0,5;"oui; non";"non")', '=IF(A1>0.5,"oui; non","non")'),
        ("=ARRONDI(MOYENNE(B2:B6);2)", "=ROUND(AVERAGE(B2:B6),2)"),
        ("=RECHERCHEX(A2;B:B;C:C)", "=_xlfn.XLOOKUP(A2,B:B,C:C)"),
        ("=SUM(B2:B6)", "=SUM(B2:B6)"),
        ("='Données 2026'!B2*2", "='Données 2026'!B2*2"),
    ],
)
def test_traduire_formule(francais: str, anglais: str):
    assert traduire_formule(francais) == anglais


def test_decaler_lignes_garde_le_texte_et_les_noms_de_feuille():
    assert decaler_lignes('=SUMIF(D2:D6,"A1",B2:B6)+Q1!$B$1', 2) == (
        '=SUMIF(D4:D8,"A1",B4:B8)+Q1!$B$3'
    )


@pytest.mark.parametrize(
    ("texte", "valeur"),
    [("1 500 €", 1500), ("750,00 €", 750.0), ("50%", 0.5), ("0,2", 0.2), ("18 400", 18400)],
)
def test_lire_nombre(texte: str, valeur: float):
    lu = lire_nombre(texte)
    assert lu is not None
    assert lu.valeur == pytest.approx(valeur)


@pytest.mark.parametrize("texte", ["04100", "Atelier", "TVA 20 %", "07/10/2026"])
def test_lire_nombre_laisse_le_texte(texte: str):
    assert lire_nombre(texte) is None


# --- Relance du 07/12 : les dates du repli sont des dates ---------------------


@pytest.mark.asyncio
async def test_une_date_a_la_francaise_devient_une_date(tmp_path: Path):
    import datetime

    contenu = (
        "| Échéance | Client | Montant |\n|---|---|---|\n"
        "| 07/10/2026 | Ménard | 1 500 € |\n"
        "| 31/02/2026 | Martin | 200 € |\n"
        "| 07/10 | Durand | 300 € |\n"
    )
    chemin = await _classeur(tmp_path, "Échéancier", contenu)
    ws = load_workbook(chemin).active
    valeurs = {
        c.value: c for row in ws.iter_rows() for c in row if c.value is not None
    }
    date = next(v for v in valeurs if isinstance(v, datetime.datetime))
    assert date.date() == datetime.date(2026, 10, 7)
    assert valeurs[date].number_format == "DD/MM/YYYY"
    assert "31/02/2026" in valeurs, "une date impossible reste un texte"
    assert "07/10" in valeurs, "une date sans année reste un texte"


def test_les_prompts_disent_formules_en_anglais_et_numerotation(tmp_path: Path):
    """Le recalage s'en passe, mais le modèle doit le savoir (relance 0.91)."""
    skill = XlsxSkill(tmp_path)
    markdown = skill.get_markdown_prompt_addition()
    assert "=SUM(" in markdown and "SOMME" in markdown
    assert "ligne 1" in markdown and "ligne vide" in markdown
    assert "SOMME" in skill.get_system_prompt_addition()
