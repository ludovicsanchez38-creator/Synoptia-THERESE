"""0.93 (Plateau, passe 10) : « Conditions de dépôt-vente - Atelier Fictif » en grand, puis « Conditions de dépôt-vente » dessous. Données inventées."""
from io import BytesIO
from pathlib import Path

import pytest
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from app.services.skills.marques_document import meme_titre
from docx import Document
from pypdf import PdfReader


async def _produire(skill: str, titre: str, contenu: str) -> str:
    await init_skills()
    registre = get_skills_registry()
    reponse = await registre.execute(skill, SkillExecuteRequest(prompt=titre, title=titre, context={"_demande_lue": True}), contenu)
    octets = (Path(registre.output_dir) / reponse.file_name).read_bytes()
    if skill == "pdf-pro":
        return "\n".join(p.extract_text() for p in PdfReader(BytesIO(octets)).pages)
    return "\n".join(p.text for p in Document(BytesIO(octets)).paragraphs)


@pytest.mark.parametrize(("skill", "titre", "contenu"), [
    ("pdf-pro", "Conditions de dépôt-vente - Atelier Fictif", "# Conditions de dépôt-vente\n\nRelevé le 5 du mois."),
    ("docx-pro", "Conditions de dépôt-vente - Atelier Fictif", "Atelier Fictif\n3 rue des Lilas\n\n# Conditions de dépôt-vente\n\nRelevé le 5 du mois."),
    ("docx-pro", "Conditions de dépôt-vente", "CONDITIONS DE DÉPÔT-VENTE\n\nArticle 1\n\nRelevé le 5 du mois.")])
async def test_le_titre_ne_se_repete_pas(skill, titre, contenu):
    lu = " ".join((await _produire(skill, titre, contenu)).split()).casefold()
    assert lu.count("conditions de dépôt-vente") == 1 and "relevé le 5 du mois" in lu


async def test_un_premier_titre_different_reste():
    lu = await _produire("pdf-pro", "Synthèse de l'année", "# Les ventes\n\nEn hausse.")
    assert "Synthèse de l'année" in lu and "Les ventes" in lu and not meme_titre("Les ventes", "Synthèse de l'année")


async def test_un_titre_ecrit_un_cran_trop_bas_reste_le_titre():
    """« ## CONVENTION DE DÉPÔT-VENTE », sous l'en-tête recopié, s'imprimait après le nom du fichier en grand."""
    lu = await _produire("docx-pro", "Convention de dépôt-vente - Atelier Fictif", "Atelier Fictif\n3 rue des Lilas\n\n## CONVENTION DE DÉPÔT-VENTE\n\nEntre les parties.\n\n## 1. Pièces\n\nDes bols.")
    assert lu.casefold().count("convention de dépôt-vente") == 1 and "1. Pièces" in lu
