"""0.92.1, vague de personas du 17/12 (D-15) : un récapitulatif dont chaque
somme glisse d'une ligne sous ses données.

Constat (Mistral, une fois sur deux) : trente relevés empilés sur une même
feuille (en-tête, 30 jours, ligne vide), récapitulatif posé en bas de
feuille. Chaque total valait `=SUM(B5:B34)` pour des données en `B4:B33` :
le premier jour oublié, la ligne vide d'après prise. Le total général
additionnait les mêmes trente plages. Trente totaux faux, aucun refus, et
la réponse disait « Rien ne manque ».

Aucun contrôle ne le voyait : `plage_decalee` ne refuse qu'une plage qui
contient un en-tête (ici la ligne prise en trop est vide), `plage_tronquee`
ne regarde que les formules à critères, et `_totaux_de_bloc_decales` ne vise
qu'un total collé sous son propre bloc.

Une somme d'une colonne dont la plage est la série de nombres décalée en
entier (elle laisse les premières lignes de la série et prend autant de
cellules vides après sa fin, ou l'inverse) est refusée, plage juste citée.
Une plage qui couvre la série, un sous-total, une plage qui commence après
un en-tête sur deux lignes ou qui s'arrête avant une ligne vide passent.

Données inventées.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.code_executor import LivrableFaux
from app.services.skills.formules_tableur import verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill


def _ventes(magasin: int, jour: int) -> int:
    return 300 + (magasin * 37 + jour * 53) % 600


def _recapitulatif(tmp_path: Path, *, glisse: int = 0, magasins: int = 30, general: str = "somme_des_plages") -> Path:
    """La forme du classeur de la trace : titre, ligne vide, puis pour chaque
    magasin un en-tête, 30 jours et une ligne vide ; le récapitulatif en bas."""
    wb = openpyxl.Workbook()
    f = wb.active
    f.title = "Données"
    f.append(["Récapitulatif ventes novembre 2026"])
    f.append([])
    debuts = []
    for magasin in range(1, magasins + 1):
        f.append(["Date", "Ventes (EUR)"])
        debuts.append(f.max_row + 1)
        for jour in range(1, 31):
            f.append([datetime(2026, 11, jour), _ventes(magasin, jour)])
        f.append([])
    f.append(["Magasin", "Total ventes (EUR)"])
    plages = [f"B{d + glisse}:B{d + 29 + glisse}" for d in debuts]
    for n, plage in enumerate(plages, start=1):
        f.append([f"Magasin {n:02d}", f"=SUM({plage})"])
    if general == "somme_des_plages":
        f.append(["Total général", "=" + "+".join(f"SUM({p})" for p in plages)])
    else:
        f.append(["Total général", f"=SUM(B{debuts[0]}:B{debuts[-1] + 29})"])
    chemin = tmp_path / f"recap-{glisse}-{general}.xlsx"
    wb.save(chemin)
    return chemin


def test_les_trente_totaux_glisses_d_une_ligne_sont_refuses(tmp_path):
    erreurs = verifier_classeur(_recapitulatif(tmp_path, glisse=1))
    texte = "\n".join(erreurs)
    # Magasin 01 en ligne 964, comme dans la trace.
    assert "Données!B964 =SUM(B5:B34) " in texte, texte
    assert "B4:B33" in texte
    assert "laisse B4" in texte and "B34" in texte
    assert "Données!B993 =SUM(B933:B962) " in texte  # magasin 30
    assert "B932:B961" in texte
    # Le total général additionne les mêmes plages : refusé lui aussi.
    assert any(e.startswith("Données!B994 ") for e in erreurs), texte
    assert len(erreurs) == 31


async def test_par_le_repli_le_recapitulatif_glisse_est_refuse(tmp_path):
    parties = []
    for magasin in range(1, 4):
        lignes = ["| Date | Ventes (EUR) |", "|---|---|"]
        lignes += [f"| {jour:02d}/11/2026 | {_ventes(magasin, jour)} |" for jour in range(1, 31)]
        parties.append("\n".join(lignes))
    recap = ["| Magasin | Total ventes (EUR) |", "|---|---|"]
    for magasin in range(1, 4):
        d = 4 + (magasin - 1) * 32 + 1  # une ligne trop bas
        recap.append(f"| Magasin {magasin:02d} | =SUM(B{d}:B{d + 29}) |")
    parties.append("\n".join(recap))
    with pytest.raises(LivrableFaux) as refus:
        await XlsxSkill(tmp_path).execute(SkillParams(title="Récap", content="\n\n".join(parties)))
    message = str(refus.value)
    assert "=SUM(B5:B34)" in message and "B4:B33" in message, message
    assert not list(tmp_path.glob("*.xlsx"))  # rien n'est annoncé


async def test_par_le_repli_le_recapitulatif_juste_passe(tmp_path):
    parties = []
    for magasin in range(1, 4):
        lignes = ["| Date | Ventes (EUR) |", "|---|---|"]
        lignes += [f"| {jour:02d}/11/2026 | {_ventes(magasin, jour)} |" for jour in range(1, 31)]
        parties.append("\n".join(lignes))
    recap = ["| Magasin | Total ventes (EUR) |", "|---|---|"]
    for magasin in range(1, 4):
        d = 4 + (magasin - 1) * 32
        recap.append(f"| Magasin {magasin:02d} | =SUM(B{d}:B{d + 29}) |")
    parties.append("\n".join(recap))
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Récap", content="\n\n".join(parties)))
    assert verifier_classeur(resultat.file_path) == []


@pytest.mark.parametrize("general", ["somme_des_plages", "une_seule_plage"])
def test_le_recapitulatif_juste_passe(tmp_path, general):
    assert verifier_classeur(_recapitulatif(tmp_path, general=general)) == []


# --- Faux refus écartés -------------------------------------------------


def _serie(tmp_path: Path, formule: str, *, entete: list[list[str]] | None = None, titre_vide: bool = True) -> Path:
    """Titre, ligne vide, en-tête (une ou deux lignes), 30 nombres, ligne vide,
    puis la formule essayée deux lignes plus bas, colonne B."""
    wb = openpyxl.Workbook()
    f = wb.active
    f.title = "Données"
    f.append(["Ventes"])
    if titre_vide:
        f.append([])
    for ligne in entete if entete is not None else [["Date", "Ventes (EUR)"]]:
        f.append(ligne)
    for jour in range(1, 31):
        f.append([datetime(2026, 11, jour), _ventes(1, jour)])
    f.append([])
    f.append(["Total", formule])
    chemin = tmp_path / "serie.xlsx"
    wb.save(chemin)
    return chemin


@pytest.mark.parametrize(
    "formule",
    [
        "=SUM(B4:B33)",  # la série entière
        "=SUM(B4:B34)",  # la série et la ligne vide d'après, sans rien laisser
        "=SUM(B11:B17)",  # une semaine au milieu
        "=SUM(B27:B33)",  # la dernière semaine
        "=SUM(B27:B34)",  # la dernière semaine et la ligne vide d'après
        "=SUM(B4:B10)+SUM(B11:B33)",  # deux sous-totaux qui se suivent
    ],
)
def test_une_somme_legitime_passe(tmp_path, formule):
    assert verifier_classeur(_serie(tmp_path, formule)) == []


def test_une_plage_apres_un_en_tete_sur_deux_lignes_passe(tmp_path):
    """En-tête en lignes 3 et 4, données en 5 à 34, ligne vide en 35."""
    chemin = _serie(
        tmp_path,
        "=SUM(B5:B34)",
        entete=[["Date", "Ventes"], ["", "(EUR)"]],
    )
    assert verifier_classeur(chemin) == []


def test_une_somme_qui_s_arrete_avant_la_ligne_vide_passe(tmp_path):
    """Sans en-tête : données en 3 à 32, ligne vide en 33."""
    chemin = _serie(tmp_path, "=SUM(B3:B32)", entete=[])
    assert verifier_classeur(chemin) == []


def test_un_total_de_sous_bloc_passe(tmp_path):
    wb = openpyxl.Workbook()
    f = wb.active
    f.append(["Poste", "Montant"])
    f.append(["Loyer", 900])
    f.append(["Énergie", 120])
    f.append(["Sous-total charges fixes", "=SUM(B2:B3)"])
    f.append(["Achats", 450])
    f.append(["Transport", 80])
    f.append(["Sous-total charges variables", "=SUM(B5:B6)"])
    f.append([])
    f.append(["Total", "=B4+B7"])
    chemin = tmp_path / "sous-blocs.xlsx"
    wb.save(chemin)
    assert verifier_classeur(chemin) == []


def test_la_plage_glissee_vers_le_haut_sur_une_ligne_vide_est_refusee(tmp_path):
    """Sans en-tête : données en 3 à 32, la plage prend la ligne vide 2 et laisse B32."""
    erreurs = verifier_classeur(_serie(tmp_path, "=SUM(B2:B31)", entete=[]))
    assert len(erreurs) == 1, erreurs
    assert "B3:B32" in erreurs[0] and "laisse B32" in erreurs[0]


def test_une_plage_sur_un_autre_onglet_aussi(tmp_path):
    wb = openpyxl.Workbook()
    f = wb.active
    f.title = "Relevés"
    f.append(["Date", "Ventes (EUR)"])
    for jour in range(1, 31):
        f.append([datetime(2026, 11, jour), _ventes(2, jour)])
    f.append([])
    recap = wb.create_sheet("Récapitulatif")
    recap.append(["Magasin", "Total"])
    recap.append(["Magasin 01", "=SUM(Relevés!B3:B32)"])
    recap.append(["Magasin 01 bis", "=SUM('Relevés'!B2:B31)"])
    chemin = tmp_path / "onglets.xlsx"
    wb.save(chemin)
    erreurs = verifier_classeur(chemin)
    assert len(erreurs) == 1, erreurs
    assert erreurs[0].startswith("Récapitulatif!B2 ") and "B2:B31" in erreurs[0]


# --- Rejeu des classeurs justes d'une vague de personas ------------------
# Les classeurs ne sont pas dans le dépôt : donner leur dossier dans
# THERESE_CLASSEURS_JUSTES pour les rejouer, sinon l'essai est sauté.

_DOSSIER_JUSTES = os.environ.get("THERESE_CLASSEURS_JUSTES", "")
_JUSTES = sorted(Path(_DOSSIER_JUSTES).rglob("*.xlsx")) if _DOSSIER_JUSTES else []


@pytest.mark.skipif(not _JUSTES, reason="THERESE_CLASSEURS_JUSTES non renseigné")
@pytest.mark.parametrize("chemin", _JUSTES, ids=lambda p: p.parent.name + "-" + p.name)
def test_les_classeurs_justes_d_une_vague_restent_acceptes(chemin):
    assert verifier_classeur(chemin) == []
