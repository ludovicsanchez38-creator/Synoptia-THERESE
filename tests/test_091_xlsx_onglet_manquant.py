"""0.91, cinquième vague de personas (08/12) : Camille, notes de frais, Synthetic.

Le modèle pose les totaux par collaborateur sur un onglet « Total par
collaborateur » avec `=SUMIF($B$2:$B$7,"Camille Roux",$D$2:$D$7)` sans nom
d'onglet. Recalée en `$B$4:$B$9`, la plage se lit sur son propre onglet et se
contient elle-même : référence circulaire, classeur refusé deux fois de suite
avec une phrase en jargon (« Total par collaborateur!B4 =SUMIF(…) donne
référence circulaire ; … et 4 autre(s) »), et le modèle, qui relit ce refus,
refait la même faute. La règle des sections du lot docs3 ne la déplace pas :
ses plages s'arrêtent à la ligne 7, que la section occupe elle-même.

Les deux Markdown ci-dessous sont reconstruits (l'argument `content` n'est
conservé nulle part) : rejoués sur la base 62b7e8bd, ils redonnent le refus
mot pour mot (10 erreurs, « et 4 autre(s) ») et le score de recalage de
`moteur.log` à la décimale : {2: 32.67, 0: 16.67} pour la demande,
{2: 35.67, 0: 18.67} pour la suite « Justificatif fourni ».
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.code_executor import LivrableFaux
from app.services.skills.formules_tableur import _Evaluateur, _nombre, verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from app.services.workspace_tools import _message_de_refus, texte_du_document_pour_l_ecran
from openpyxl import Workbook, load_workbook

LIGNES = [
    ("03/11/2026", "Camille Roux", "Train Manosque - Marseille, rendez-vous client", "48.50", "9.70", "oui"),
    ("05/11/2026", "Julien Mercier", "Déjeuner client", "62.00", "6.20", "non"),
    ("10/11/2026", "Sophie Blanc", "Fournitures de bureau", "35.80", "7.16", "oui"),
    ("14/11/2026", "Camille Roux", "Carburant véhicule de service", "70.00", "14.00", "oui"),
    ("19/11/2026", "Julien Mercier", "Hôtel 1 nuit, salon professionnel", "95.00", "9.50", "oui"),
    ("25/11/2026", "Sophie Blanc", "Abonnement logiciel", "29.00", "5.80", "non"),
]
NOMS = ("Camille Roux", "Julien Mercier", "Sophie Blanc")


def _section(*, total_des_totaux: bool = False) -> str:
    lignes = [
        "## Total par collaborateur",
        "",
        "| Collaborateur | Total HT | Total TVA | Total TTC |",
        "|---|---|---|---|",
    ]
    for nom in NOMS:
        lignes.append(
            f'| {nom} | =SUMIF($B$2:$B$7,"{nom}",$D$2:$D$7) | =SUMIF($B$2:$B$7,"{nom}",$E$2:$E$7) '
            f'| =SUMIF($B$2:$B$7,"{nom}",$F$2:$F$7) |'
        )
    if total_des_totaux:
        lignes.append("| TOTAL GÉNÉRAL | =SUM(B2:B4) | =SUM(C2:C4) | =SUM(D2:D4) |")
    else:
        lignes.append("| TOTAL GÉNÉRAL | =SUM(D2:D7) | =SUM(E2:E7) | =SUM(F2:F7) |")
    return "\n".join(lignes) + "\n"


def _donnees(*, justificatif: bool, titre: str = "Données", total: bool | None = None) -> str:
    entete = "| Date | Collaborateur | Motif | Montant HT | TVA | TTC |" + (" Justificatif fourni |" if justificatif else "")
    lignes = [f"## {titre}", "", entete, "|---" * (7 if justificatif else 6) + "|"]
    for i, (date, nom, motif, ht, tva, just) in enumerate(LIGNES, start=2):
        ligne = f"| {date} | {nom} | {motif} | {ht} | {tva} | =D{i}+E{i} |"
        lignes.append(ligne + (f" {just} |" if justificatif else ""))
    if justificatif:
        lignes.append("| TOTAL GÉNÉRAL | | | =SUM(D2:D7) | =SUM(E2:E7) | =SUM(F2:F7) | |")
    elif total:
        lignes.append("| TOTAL GÉNÉRAL | | | =SUM(D2:D7) | =SUM(E2:E7) | =SUM(F2:F7) |")
    return "\n".join(lignes) + "\n\n"


ENTREE_DEMANDE = _donnees(justificatif=False) + _section()
ENTREE_SUITE = _donnees(justificatif=True) + _section()
# Variante plausible (non vue au journal) : le total des totaux lit l'onglet
# des totaux lui-même, sous un en-tête « Total HT » ; il reste tel quel.
ENTREE_TOTAL_DES_TOTAUX = _donnees(justificatif=False, total=True) + _section(total_des_totaux=True)


async def _classeur(tmp_path: Path, contenu: str) -> Path:
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title="Essai", content=contenu))
    return Path(resultat.file_path)


def _valeurs(chemin: Path) -> dict[str, list[float]]:
    classeur = load_workbook(chemin)
    feuille = classeur["Total par collaborateur"]
    evaluateur = _Evaluateur(classeur)
    valeurs: dict[str, list[float]] = {}
    for ligne in range(4, 8):
        libelle = feuille.cell(row=ligne, column=1).value
        valeurs[str(libelle)] = [
            round(_nombre(evaluateur.cellule(feuille, ligne, col)), 2) for col in (2, 3, 4)
        ]
    return valeurs


def _attendu() -> dict[str, list[float]]:
    attendu: dict[str, list[float]] = {}
    for nom in NOMS:
        ht = sum(float(r[3]) for r in LIGNES if r[1] == nom)
        tva = sum(float(r[4]) for r in LIGNES if r[1] == nom)
        attendu[nom] = [round(ht, 2), round(tva, 2), round(ht + tva, 2)]
    ht = sum(float(r[3]) for r in LIGNES)
    tva = sum(float(r[4]) for r in LIGNES)
    attendu["TOTAL GÉNÉRAL"] = [round(ht, 2), round(tva, 2), round(ht + tva, 2)]
    return attendu


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("entree", "total"),
    [
        (ENTREE_DEMANDE, "=SUM('Données'!D4:D9)"),
        (ENTREE_SUITE, "=SUM('Données'!D4:D9)"),
        (ENTREE_TOTAL_DES_TOTAUX, "=SUM(B4:B6)"),
    ],
    ids=["demande", "suite", "total-des-totaux"],
)
async def test_les_totaux_par_collaborateur_lisent_l_onglet_des_donnees(
    tmp_path: Path, entree: str, total: str
) -> None:
    chemin = await _classeur(tmp_path, entree)
    feuille = load_workbook(chemin)["Total par collaborateur"]
    assert feuille["B4"].value == "=SUMIF('Données'!$B$4:$B$9,\"Camille Roux\",'Données'!$D$4:$D$9)"
    assert feuille["B7"].value == total
    assert verifier_classeur(chemin) == []
    assert _valeurs(chemin) == _attendu()


def _deux_onglets_de_donnees(tmp_path: Path) -> Path:
    """Chemin « code » : deux onglets de même forme, la formule vise lequel ?"""
    classeur = Workbook()
    for index, titre in enumerate(("Données", "Octobre")):
        feuille = classeur.active if index == 0 else classeur.create_sheet(titre)
        assert feuille is not None
        feuille.title = titre
        feuille.append([titre])
        feuille.append([])
        feuille.append(["Date", "Collaborateur", "Motif", "Montant HT", "TVA", "TTC"])
        for i, (_date, nom, motif, ht, tva, _j) in enumerate(LIGNES, start=4):
            feuille.append([None, nom, motif, float(ht), float(tva), f"=D{i}+E{i}"])
    totaux = classeur.create_sheet("Total par collaborateur")
    totaux.append(["Total par collaborateur"])
    totaux.append([])
    totaux.append(["Collaborateur", "Total HT", "Total TVA", "Total TTC"])
    for nom in NOMS:
        totaux.append([nom] + [f'=SUMIF($B$4:$B$9,"{nom}",${c}$4:${c}$9)' for c in "DEF"])
    chemin = tmp_path / "deux.xlsx"
    classeur.save(chemin)
    return chemin


def test_sans_onglet_certain_le_refus_dit_le_metier_puis_le_geste(tmp_path: Path) -> None:
    erreurs = verifier_classeur(_deux_onglets_de_donnees(tmp_path))
    assert erreurs, "le classeur reste refusé : deux onglets candidats"
    premiere = erreurs[0]
    assert premiere.startswith(
        "les totaux par collaborateur (onglet « Total par collaborateur ») ne lisent pas le tableau des données"
    )
    assert "« Données » ou « Octobre »" in premiere
    assert "nom de l'onglet" in premiere and "'Données'!$B$4:$B$9" in premiere
    assert not any("donne référence circulaire" in e for e in erreurs)

    # À l'écran : la phrase du métier vient d'abord, aucune adresse de cellule
    # avant elle ; au modèle : la même cause, le geste, et sa consigne à lui.
    pour_le_modele = _message_de_refus(str(LivrableFaux(erreurs)))
    pour_l_ecran = texte_du_document_pour_l_ecran(pour_le_modele)
    assert pour_l_ecran.startswith(
        "Le classeur n'a pas été créé, il serait faux : les totaux par collaborateur"
    )
    assert pour_l_ecran.index("ne lisent pas") < pour_l_ecran.index("=SUMIF")
    assert "Redemande le classeur" in pour_l_ecran
    assert "rappelle cet outil" not in pour_l_ecran
    assert "'Données'!$B$4:$B$9" in pour_le_modele
    assert "porte le nom de cet onglet" in pour_le_modele


@pytest.mark.asyncio
async def test_deux_onglets_candidats_ne_sont_pas_rattrapes(tmp_path: Path) -> None:
    entree = _donnees(justificatif=False) + _donnees(justificatif=False, titre="Octobre") + _section()
    with pytest.raises(LivrableFaux) as refus:
        await _classeur(tmp_path, entree)
    assert "ne lisent pas le tableau des données" in str(refus.value)


@pytest.mark.asyncio
async def test_un_onglet_qui_lit_son_propre_tableau_ne_change_pas(tmp_path: Path) -> None:
    """Garde : un second onglet autonome, dont les plages tombent aussi sur
    le tableau du premier, garde ses formules."""
    entree = _donnees(justificatif=False) + (
        "## Budget\n\n| Poste | Prévu | Réel | Écart |\n|---|---|---|---|\n"
        "| Déplacements | 300 | 280 | =C2-B2 |\n| Repas | 150 | 170 | =C3-B3 |\n"
        "| Fournitures | 80 | 60 | =C4-B4 |\n| Logiciels | 40 | 40 | =C5-B5 |\n"
        "| Hôtels | 200 | 190 | =C6-B6 |\n| Divers | 30 | 25 | =C7-B7 |\n"
        "| TOTAL | =SUM(B2:B7) | =SUM(C2:C7) | =SUM(D2:D7) |\n"
    )
    chemin = await _classeur(tmp_path, entree)
    feuille = load_workbook(chemin)["Budget"]
    assert feuille["B10"].value == "=SUM(B4:B9)"
    assert feuille["D4"].value == "=C4-B4"
