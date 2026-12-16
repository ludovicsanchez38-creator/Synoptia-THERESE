"""0.92 (défauts du 14/12, point 4) : l'aperçu de la carte dit la même chose
que le fichier : nombre de graphiques, formules qui ne lisent que du vide.

Avant : l'aperçu ne montrait que les cellules. Une carte « un Excel avec des
graphiques » ne disait pas qu'aucun graphique ne serait posé, ni que 62
formules sur 64 lignes ne liraient que des cellules vides.

Données inventées : une action fictive, des cours fabriqués.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.apercu_classeur import CLE_APERCU, CLE_GRILLE, poser_apercu_du_classeur
from app.services.skills.base import SkillParams
from app.services.skills.bilan_classeur import bilan_du_fichier
from app.services.skills.xlsx_generator import XlsxSkill

from tests.test_092_xlsx_formules_sur_du_vide import cours_gardes
from tests.test_092_xlsx_graphiques_reels import serie_de_cours


@pytest.mark.asyncio
async def test_l_apercu_compte_le_graphique_que_le_fichier_aura(tmp_path):
    contenu = serie_de_cours(60)
    arguments = {"format": "xlsx", "title": "Action fictive", "content": contenu}
    poser_apercu_du_classeur(arguments, demande="un Excel avec une courbe du cours")
    constats = arguments[CLE_GRILLE]["constats"]
    assert constats[0] == "1 graphique : courbe (onglet « Données »)."
    assert constats[0] in arguments[CLE_APERCU]
    # Le fichier créé avec ces arguments a bien ce graphique.
    resultat = await XlsxSkill(tmp_path).execute(SkillParams(
        title="Action fictive", content=contenu, metadata={"_graphiques_demandes": True},
    ))
    assert bilan_du_fichier(Path(resultat.file_path)).graphiques == ["courbe"]


def test_l_apercu_dit_qu_aucun_graphique_ne_sera_pose_et_pourquoi():
    arguments = {"format": "xlsx", "title": "Action fictive", "content": cours_gardes(64, remplis=2)}
    poser_apercu_du_classeur(arguments, demande="un Excel avec des graphiques")
    constats = arguments[CLE_GRILLE]["constats"]
    assert "Aucun graphique dans ce classeur." in constats
    assert any("« Cours (€) » : 2 valeurs sur 64 lignes" in c for c in constats)
    assert any("119 formules sur 123 ne lisent que des cellules vides" in c for c in constats)


def test_sans_graphique_ni_vide_l_apercu_ne_change_pas():
    arguments = {
        "format": "xlsx", "title": "Ventes",
        "content": "| Produit | Prix | Qté | Total |\n|---|---|---|---|\n| Stylo | 2 | 4 | =B2*C2 |\n",
    }
    poser_apercu_du_classeur(arguments, demande="un tableau des ventes")
    assert "constats" not in arguments[CLE_GRILLE]
