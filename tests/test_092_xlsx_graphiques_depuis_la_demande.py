"""0.92 (défauts du 14/12, point 7) : la génération lancée depuis la demande
elle-même (« Produire » de l'accueil, skill détecté dans le message) lit
aussi la demande d'un graphique.

La carte de generate_document pose `_graphiques_demandes` ; ces deux autres
chemins passent par le registre avec le message de l'utilisateur comme
prompt, sans cette indication : leur classeur restait sans graphique.

Données inventées : une action fictive, des cours fabriqués.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from app.services.skills.base import SkillExecuteRequest
from app.services.skills.registry import SkillsRegistry
from app.services.skills.xlsx_generator import XlsxSkill

from tests.test_092_xlsx_graphiques_reels import serie_de_cours


def _registre(dossier: Path) -> SkillsRegistry:
    registre = SkillsRegistry()
    registre._output_dir = dossier
    registre.register(XlsxSkill(dossier))
    return registre


def _graphiques(dossier: Path, nom: str) -> list[str]:
    with zipfile.ZipFile(dossier / nom) as archive:
        return [n for n in archive.namelist() if n.startswith("xl/charts/chart")]


@pytest.mark.asyncio
async def test_le_message_qui_demande_un_graphique_suffit(tmp_path):
    reponse = await _registre(tmp_path).execute(
        "xlsx-pro",
        SkillExecuteRequest(prompt="Fais-moi un Excel avec des graphiques du cours fictif", title="Cours"),
        serie_de_cours(60),
    )
    assert reponse.success and reponse.file_name
    assert len(_graphiques(tmp_path, reponse.file_name)) == 1


@pytest.mark.asyncio
async def test_l_indication_de_la_carte_prime_sur_le_texte(tmp_path):
    reponse = await _registre(tmp_path).execute(
        "xlsx-pro",
        SkillExecuteRequest(
            prompt="Cours avec graphiques", title="Cours", context={"_graphiques_demandes": False},
        ),
        serie_de_cours(60),
    )
    assert reponse.success and reponse.file_name
    assert _graphiques(tmp_path, reponse.file_name) == []
