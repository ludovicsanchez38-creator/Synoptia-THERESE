"""0.90.2 (campagne Nadia du 08/12, défaut 4) : la carte d'un classeur montre
ce qui sera écrit.

Avant : la carte affichait les arguments du modèle, `5` et `=C2*D2/100`
(Synthetic), `=B2*C2` (Mistral) ; le fichier contenait 0,05 affiché « 5 % »
et `=C4*D4`, `=B4*C4`. L'aperçu lit maintenant le classeur construit en
mémoire par le code de l'exécution.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from app.routers import chat
from app.services import tool_confirmations
from app.services.skills.apercu_classeur import CLE_APERCU, poser_apercu_du_classeur
from app.services.skills.base import SkillParams
from app.services.skills.xlsx_generator import XlsxSkill
from openpyxl import load_workbook

SYNTHETIC = """| Produit | Catégorie | Prix (€) | Taux (%) | Montant (€) |
|---|---|---|---|---|
| Stylo | Bureau | 200 | 5 | =C2*D2/100 |
| Cahier | Bureau | 300 | 5 | =C3*D3/100 |
"""

MISTRAL = """| Produit | Prix (€) | Quantité | Total (€) |
|---|---|---|---|
| Stylo | 2.5 | 4 | =B2*C2 |
| Cahier | 3 | 2 | =B3*C3 |
"""

SANS_CALCUL = """| Nom | Ville |
|---|---|
| Léa | Manosque |
| Hugo | Forcalquier |
"""


async def _formules_du_fichier(tmp_path: Path, contenu: str) -> list[str]:
    skill = XlsxSkill(tmp_path)
    chemin = tmp_path / "classeur.xlsx"
    await skill._fallback_execute(SkillParams(title="Ventes", content=contenu), "id", chemin)
    wb = load_workbook(chemin)
    return [
        c.value for ws in wb.worksheets for rangee in ws.iter_rows() for c in rangee
        if isinstance(c.value, str) and c.value.startswith("=")
    ]


@pytest.mark.asyncio
async def test_le_taux_se_montre_en_pourcentage_et_la_formule_sans_cent(tmp_path):
    arguments = {"format": "xlsx", "title": "Ventes", "content": SYNTHETIC}
    poser_apercu_du_classeur(arguments)
    apercu = arguments[CLE_APERCU]
    assert "5 %" in apercu
    assert "=C4*D4" in apercu and "=C5*D5" in apercu
    assert "/100" not in apercu and "=C2" not in apercu
    assert "| 5 |" not in apercu
    # Ce que la carte montre est ce que le fichier contient, formule par formule.
    formules = await _formules_du_fichier(tmp_path, SYNTHETIC)
    assert formules == re.findall(r"=[A-Z0-9*/+().$:,-]+", apercu)
    assert arguments["content"] == SYNTHETIC


@pytest.mark.asyncio
async def test_les_formules_suivent_les_lignes_du_tableau(tmp_path):
    arguments = {"format": "xlsx", "title": "Ventes", "content": MISTRAL}
    poser_apercu_du_classeur(arguments)
    apercu = arguments[CLE_APERCU]
    assert "=B4*C4" in apercu and "=B5*C5" in apercu
    assert "=B2*C2" not in apercu
    assert "2,50 €" in apercu
    formules = await _formules_du_fichier(tmp_path, MISTRAL)
    assert formules == re.findall(r"=[A-Z0-9*/+().$:,-]+", apercu)


def test_un_classeur_sans_taux_ni_formule_garde_son_apercu():
    arguments = {"format": "xlsx", "title": "Carnet", "content": SANS_CALCUL}
    poser_apercu_du_classeur(arguments)
    assert CLE_APERCU not in arguments
    assert arguments["content"] == SANS_CALCUL


def test_un_echec_de_construction_garde_l_apercu_actuel(monkeypatch):
    def casse(self, params):
        raise RuntimeError("construction impossible")

    monkeypatch.setattr(XlsxSkill, "construire_classeur", casse)
    arguments = {"format": "xlsx", "title": "Ventes", "content": SYNTHETIC}
    poser_apercu_du_classeur(arguments)
    assert CLE_APERCU not in arguments
    assert arguments["content"] == SYNTHETIC


def test_un_autre_format_n_a_pas_d_apercu():
    arguments = {"format": "docx", "content": SYNTHETIC}
    poser_apercu_du_classeur(arguments)
    assert CLE_APERCU not in arguments


def test_la_carte_reprise_garde_l_apercu():
    arguments = {"format": "xlsx", "title": "Ventes", "content": SYNTHETIC}
    poser_apercu_du_classeur(arguments)
    ident = tool_confirmations.register_pending("generate_document", arguments, "fil-apercu")
    try:
        cartes = tool_confirmations.cartes_du_fil("fil-apercu")
        carte = next(c for c in cartes if c["confirmation_id"] == ident)
        assert carte["arguments"][CLE_APERCU] == arguments[CLE_APERCU]
    finally:
        tool_confirmations.pop_pending(ident, fil="fil-apercu")


def test_les_cellules_de_l_apercu_restent_distinctes_au_retour_dans_le_fil():
    contenu = json.dumps({
        "headers": ["Point", "Qui", "Heures", "Total"],
        "rows": [["Emplacement | accès secours", "", 4, "=C4*10"]],
    }, ensure_ascii=False, indent=2)
    arguments = {"format": "xlsx", "title": "Budget du marché", "content": contenu}
    poser_apercu_du_classeur(arguments)
    grille = arguments["_apercu_classeur"]
    assert grille["feuilles"][0]["lignes"] == [
        ["Budget du marché"],
        ["Point", "Qui", "Heures", "Total"],
        ["Emplacement | accès secours", "", "4", "=C4*10"],
        ["Rédigé avec l’IA de THÉRÈSE"],
    ]

    ident = tool_confirmations.register_pending("generate_document", arguments, "fil-grille")
    try:
        carte = next(c for c in tool_confirmations.cartes_du_fil("fil-grille") if c["confirmation_id"] == ident)
        assert carte["arguments"]["_apercu_classeur"] == grille
    finally:
        tool_confirmations.pop_pending(ident, fil="fil-grille")


def test_la_conversion_locale_porte_l_apercu():
    issue = chat._preparer_tableur_local(
        "Convertis ce tableau en Excel :\n" + SYNTHETIC, "fil-conversion", None,
    )
    assert issue is not None
    carte = issue.confirmation if hasattr(issue, "confirmation") else issue[1]
    try:
        assert "=C4*D4" in carte["arguments"][CLE_APERCU]
    finally:
        tool_confirmations.pop_pending(carte["confirmation_id"], fil="fil-conversion")
