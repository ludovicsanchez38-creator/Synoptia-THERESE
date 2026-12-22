"""0.91, campagne de personas du 07/12 : Excel du repli Markdown.

Dans le chat, Mistral comme Synthetic remplissent `generate_document` avec
du Markdown : chaque Excel du chat passe par le repli (`moteur.log` des
quatre personas : « Pas de bloc Python détecté »). Trois défauts relus
dans leurs fichiers (`/data/campagne-personas-091/`) :
- Camille (Mistral, notes de frais) : dates « 2026-11-05 » restées du
  texte, TTC écrit en chiffres, aucun format monétaire ;
- Bruno (Synthetic, inventaire) : `=EDATE(D4,36)` affiché 45363, la
  formule n'avait aucun format de date ;
- Nadia (Mistral, mandats) : honoraires et « jours depuis la signature »
  figés (« 65 jours » faux le lendemain).
Les tableaux ci-dessous reprennent leurs données. Chaque test ouvre le
fichier écrit et lit formule, type et format de nombre.
"""

from __future__ import annotations

import datetime
from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.formules_tableur import verifier_classeur
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

NOTES_DE_FRAIS_CAMILLE = """## Détail des notes de frais
| Date | Collaborateur | Nature | Montant HT (€) | TVA (€) | Montant TTC (€) |
|---|---|---|---|---|---|
| 2026-11-05 | Lambert | Km | 85 | 0 | 85 |
| 2026-11-08 | Ortiz | Repas | 32.5 | 3.25 | 35.75 |
| 2026-11-12 | Fabre | Repas | 45 | 4.5 | 49.5 |
| 2026-11-14 | Lambert | Parking | 12 | 2.4 | 14.4 |
| 2026-11-18 | Fabre | Train | 120 | 12 | 132 |
| 2026-11-25 | Ortiz | Train | 78 | 7.8 | 85.8 |
| **Total** | | | 372.5 | 29.95 | 402.45 |
"""

INVENTAIRE_BRUNO = """## Inventaire du parc
| Poste | Utilisateur | Système | Date d'achat | Fin de garantie |
|---|---|---|---|---|
| PC-ACCUEIL-01 | Sophie Martin | Windows 10 Pro | 12/03/2021 | =EDATE(D2,36) |
| PC-COMPTA-01 | Nadia Belkacem | Windows 10 Pro | 05/07/2021 | =EDATE(D3,36) |
| PC-COMMERCE-01 | Julien Rocher | Windows 11 Pro | 18/01/2023 | =EDATE(D4,36) |
"""


def _mandats_nadia() -> str:
    """Les jours depuis la signature, comptés comme Mistral, à la date du jour."""
    aujourdhui = datetime.date.today()
    lignes = []
    for ref, client, prix, signature, taux, honoraires in (
        ("M-2026-041", "M. Ferrand", "245 000", datetime.date(2026, 10, 3), "5", "12 250"),
        ("M-2026-047", "Mme Rossi", "189 000", datetime.date(2026, 11, 14), "5", "9 450"),
        ("M-2026-052", "M. et Mme Lopez", "312 000", datetime.date(2026, 11, 28), "4.5", "14 040"),
    ):
        jours = (aujourdhui - signature).days
        lignes.append(
            f"| {ref} | {client} | {prix} | {signature:%d/%m/%Y} | {taux} | {honoraires} | {jours} |"
        )
    return (
        "## Suivi des mandats\n"
        "| Référence mandat | Client | Prix de vente (€) | Date de signature "
        "| Honoraires (%) | Honoraires calculés (€) | Jours depuis la signature |\n"
        "|---|---|---|---|---|---|---|\n" + "\n".join(lignes) + "\n"
    )


FACTURES_ECHEANCES = """## Factures de décembre
| N° | Client | Date de facture | Montant HT | TVA 20 % | TTC | Échéance |
|---|---|---|---|---|---|---|
| F-001 | Mécaplast | 2026-12-02 | 4200 | 840 | 5040 | 2027-01-01 |
| F-002 | Plastinov | 2026-12-04 | 2450 | 490 | 2940 | 2027-01-03 |
| F-003 | Atelier Delmas | 2026-12-09 | 8450 | 1690 | 10140 | 2027-01-08 |
"""


async def _classeur(tmp_path: Path, titre: str, contenu: str):
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(title=titre, content=contenu))
    chemin = Path(resultat.file_path)
    assert verifier_classeur(chemin) == []
    return load_workbook(chemin).active


def _est_format_date(format_: str) -> bool:
    return "YY" in format_.upper() and "D" in format_.upper()


def _est_format_monetaire(format_: str) -> bool:
    return "€" in format_ and "0" in format_


@pytest.mark.asyncio
async def test_camille_dates_iso_deviennent_de_vraies_dates(tmp_path: Path):
    ws = await _classeur(tmp_path, "Notes de frais", NOTES_DE_FRAIS_CAMILLE)
    assert ws["A4"].value == datetime.datetime(2026, 11, 5)
    assert ws["A4"].data_type in ("n", "d")
    assert _est_format_date(ws["A4"].number_format)


@pytest.mark.asyncio
async def test_camille_ttc_est_une_formule_depuis_ht_et_tva(tmp_path: Path):
    ws = await _classeur(tmp_path, "Notes de frais", NOTES_DE_FRAIS_CAMILLE)
    assert ws["F4"].value == "=D4+E4"
    assert ws["F9"].value == "=D9+E9"
    # Le total de la colonne reste une somme, TTC compris.
    assert ws["D10"].value == "=SUM(D4:D9)"
    assert ws["F10"].value == "=SUM(F4:F9)"


@pytest.mark.asyncio
async def test_camille_montants_au_format_monetaire(tmp_path: Path):
    ws = await _classeur(tmp_path, "Notes de frais", NOTES_DE_FRAIS_CAMILLE)
    for adresse in ("D4", "E5", "F4", "D10", "F10"):
        assert _est_format_monetaire(ws[adresse].number_format), adresse
    assert ws["D5"].value == 32.5 and ws["D5"].data_type == "n"


@pytest.mark.asyncio
async def test_bruno_edate_affichee_en_date(tmp_path: Path):
    ws = await _classeur(tmp_path, "Inventaire", INVENTAIRE_BRUNO)
    assert ws["E4"].value == "=EDATE(D4,36)"
    assert ws["E4"].data_type == "f"
    assert _est_format_date(ws["E4"].number_format)
    assert _est_format_date(ws["D4"].number_format)


@pytest.mark.asyncio
async def test_nadia_honoraires_et_jours_sont_des_formules(tmp_path: Path):
    ws = await _classeur(tmp_path, "Mandats", _mandats_nadia())
    # 0.90.2 : le taux « 5 » devient 0,05 au format pourcentage, la formule
    # perd son `/100` (tests/test_0902_taux_en_fraction.py).
    assert ws["F4"].value == "=C4*E4"
    assert [ws["E4"].value, ws["E6"].value] == [0.05, 0.045]
    assert ws["E6"].number_format == "0.0\\ %"
    assert ws["G4"].value == "=TODAY()-D4"
    assert ws["G6"].value == "=TODAY()-D6"
    # Des jours, pas une date ni des euros.
    assert not _est_format_date(ws["G4"].number_format)
    assert "€" not in ws["G4"].number_format
    assert _est_format_monetaire(ws["F4"].number_format)


@pytest.mark.asyncio
async def test_echeance_a_30_jours_devient_formule_de_date(tmp_path: Path):
    ws = await _classeur(tmp_path, "Factures", FACTURES_ECHEANCES)
    assert ws["C4"].value == datetime.datetime(2026, 12, 2)
    assert ws["E4"].value == "=D4*0.2"
    assert ws["F4"].value == "=D4+E4"
    assert ws["G4"].value == "=C4+30"
    assert _est_format_date(ws["G4"].number_format)
    assert _est_format_monetaire(ws["F4"].number_format)


@pytest.mark.asyncio
async def test_colonnes_sans_relation_restent_des_valeurs(tmp_path: Path):
    """Aucune formule inventée : une colonne qui ne se déduit pas des autres
    garde les chiffres du modèle."""
    contenu = """## Stock
| Article | Quantité | Prix unitaire (€) | Valeur (€) |
|---|---|---|---|
| Vis | 120 | 0.15 | 19 |
| Écrous | 80 | 0.1 | 7 |
| Rondelles | 300 | 0.02 | 5.5 |
"""
    ws = await _classeur(tmp_path, "Stock", contenu)
    assert ws["D4"].value == 19
    assert ws["D4"].data_type == "n"


# --- Karim (Synthetic), 07/12 : dates ISO refusées, consigne affichée -------

FACTURES_KARIM_ISO = """## Factures
| N° | Client | Date de facture | Montant HT | Échéance |
|---|---|---|---|---|
| F-2026-121 | Mécaplast | 2026-12-02 | 4200 | =C2+30 |
| F-2026-122 | Forges du Rhône | 2026-12-04 | 2450 | =C3+30 |
| F-2026-123 | Plastinov | 2026-12-09 | 8450 | =C4+30 |
"""


@pytest.mark.parametrize(
    "texte",
    ["2026-12-02", "02/12/2026", "02/12/26", "2 décembre 2026", "2 déc. 2026", "02 decembre 2026"],
)
def test_formes_courantes_de_date(texte: str):
    from app.services.skills.xlsx_generator import _valeur_de_cellule

    valeur, style = _valeur_de_cellule(texte)
    assert valeur == datetime.datetime(2026, 12, 2)
    assert style["format"] == "DD/MM/YYYY"


@pytest.mark.parametrize("texte", ["04100", "2 pommes 2026", "32/13/2026", "F-2026-121"])
def test_ce_qui_n_est_pas_une_date_reste_un_texte(texte: str):
    from app.services.skills.xlsx_generator import _valeur_de_cellule

    valeur, _style = _valeur_de_cellule(texte)
    assert not isinstance(valeur, datetime.datetime)


@pytest.mark.asyncio
async def test_karim_echeance_iso_n_est_plus_refusee(tmp_path: Path):
    """Avant : `LivrableFaux`, « G4 =C4+30 donne #VALUE! (calcul sur une
    cellule de texte) »."""
    ws = await _classeur(tmp_path, "Facturation", FACTURES_KARIM_ISO)
    assert ws["E4"].value == "=C4+30"
    assert _est_format_date(ws["E4"].number_format)
    assert ws["C4"].value == datetime.datetime(2026, 12, 2)


def test_refus_apres_confirmer_parle_a_l_utilisateur():
    """L'écran ne montre jamais la consigne écrite pour le modèle."""
    from app.services.skills.code_executor import LivrableFaux
    from app.services.workspace_tools import (
        _message_de_refus,
        texte_du_document_pour_l_ecran,
    )

    refus = _message_de_refus(str(LivrableFaux(
        ["Données!G4 =C4+30 donne #VALUE! (calcul sur une cellule de texte)"]
    )))
    assert "rappelle cet outil" in refus  # le modèle garde sa consigne
    ecran = texte_du_document_pour_l_ecran(refus)
    assert "G4 =C4+30 donne #VALUE!" in ecran
    assert "Aucun fichier n'a été créé" in ecran
    for interne in ("rappelle cet outil", "Corrige ces formules", "Dis à l'utilisateur", "ton contenu"):
        assert interne not in ecran

    incomplet = _message_de_refus("le contenu produit n'est pas exploitable")
    ecran = texte_du_document_pour_l_ecran(incomplet)
    assert "n'a pas été créé" in ecran
    assert "rappelle cet outil" not in ecran
    assert "Demande à l'utilisateur" not in ecran


PLANNING_MISTRAL_BANC = """# Planning de chantier
| Étape | Date de début | Durée (jours) | Date de fin | Échéance de paiement (fin + 30 j) |
|---|---|---|---|---|
| Dépose | 04/01/2027 | 5 | =B2+C2 | =D2+30 |
| Plomberie | =D2 | 7 | =B3+C3 | =D3+30 |
| Électricité | =D3 | 7 | =B4+C4 | =D4+30 |
| **Total** | | =SUM(C2:C4) | =D4 | |
"""


@pytest.mark.asyncio
async def test_planning_mistral_du_banc_dates_en_chaine(tmp_path: Path):
    """Rejoué sur le banc le 07/12 : fin = début + durée, début = fin de
    l'étape d'avant, échéance = fin + 30. Toutes ces formules sont des dates ;
    la somme des durées reste un nombre."""
    ws = await _classeur(tmp_path, "Planning", PLANNING_MISTRAL_BANC)
    assert ws["D4"].value == "=B4+C4"
    for adresse in ("D4", "E4", "B5", "D5", "E5", "E6", "D7"):
        assert ws[adresse].data_type == "f", adresse
        assert _est_format_date(ws[adresse].number_format), adresse
    assert not _est_format_date(ws["C7"].number_format)


PLANNING_SYNTHETIC_BANC = """| Étape | Date de début | Durée (jours) | Date de fin | Échéance de paiement (fin + 30 j) |
|---|---|---|---|---|
| Dépose / démolition | 04/01/2027 | 5 | =B2+C2-1 | =D2+30 |
| Plomberie | =D2+1 | 8 | =B3+C3-1 | =D3+30 |
| Électricité | =D3+1 | 8 | =B4+C4-1 | =D4+30 |
| Total |  | =SUM(C2:C4) |  |  |
"""


@pytest.mark.asyncio
async def test_planning_synthetic_du_banc_debut_plus_duree_moins_un(tmp_path: Path):
    ws = await _classeur(tmp_path, "Planning", PLANNING_SYNTHETIC_BANC)
    assert ws["D4"].value == "=B4+C4-1"
    for adresse in ("D4", "E4", "B5", "D5", "E6"):
        assert _est_format_date(ws[adresse].number_format), adresse
    assert not _est_format_date(ws["C7"].number_format)
