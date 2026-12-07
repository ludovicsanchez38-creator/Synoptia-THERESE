"""0.91, troisième vague (08/12) : Karim, PowerPoint avec Synthetic (Kimi).

La diapositive « 6. Calendrier 2026… » n'avait que son titre ; la suivante
portait « Séquence indicative… » en titre avec tout le corps. L'entrée du
modèle n'est pas conservée par le moteur : le Markdown ci-dessous est une
reconstruction qui redonne exactement ce découpage sur l'ancien code
(`## 6. Calendrier…` suivi d'un `### Séquence indicative…`).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.pptx_generator import PptxSkill
from pptx import Presentation

KARIM = """# Décarbonation des PME industrielles en 2026

## 5. Architecture cible du financement

- Bloc 1 : mesurer
- Bloc 2 : investir

## 6. Calendrier 2026 : séquence de pilotage et point d'étape au 8 décembre

### Séquence indicative, ce ne sont pas des dates officielles de clôture

- T1 2026 : cadrer
- T2 2026 : déposer
- T3 2026 : instruire

## 7. Résolutions proposées au comité de direction

- Nommer un sponsor de direction
"""


def _textes(chemin: str) -> list[list[str]]:
    return [
        [sh.text_frame.text.strip() for sh in s.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
        for s in Presentation(chemin).slides
    ]


@pytest.mark.asyncio
async def test_aucune_diapositive_de_contenu_sans_corps(tmp_path: Path):
    resultat = await PptxSkill(tmp_path).execute(SkillParams(title="Décarbonation", content=KARIM))
    diapos = _textes(str(resultat.file_path))
    assert len(diapos) == 4
    calendrier = diapos[2]
    assert calendrier[0].startswith("6. Calendrier 2026")
    assert "Séquence indicative" in calendrier[1]
    assert "T1 2026 : cadrer" in calendrier[1]
    for diapo in diapos[1:]:
        assert len(diapo) >= 2, diapo


@pytest.mark.asyncio
async def test_la_couverture_n_avale_pas_la_premiere_section(tmp_path: Path):
    resultat = await PptxSkill(tmp_path).execute(SkillParams(title="Décarbonation", content=KARIM))
    diapos = _textes(str(resultat.file_path))
    assert diapos[0][0] == "Décarbonation des PME industrielles en 2026"
    assert diapos[1][0] == "5. Architecture cible du financement"
