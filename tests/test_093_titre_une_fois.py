"""0.93, Plateau (passe 3) : le titre d'un Word s'imprimait deux fois sous une adresse recopiée."""
from pathlib import Path

import pytest
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from docx import Document

SUITE = "\n\n## Article 1. Objet\n\nLe contrat porte sur la location d'un vélo.\n\n## Article 2. Prix\n\nLe prix est de 25 € par jour."


@pytest.mark.parametrize("debut,titres", [
    ("Atelier Fictif, 3 rue des Lilas\n\n# Contrat de location", ["Contrat de location"]),
    ("# Contrat de location", ["Contrat de location"]),
    # Un autre titre plus bas : celui du document reste posé en tête.
    ("Une introduction.\n\n# Préambule", ["Contrat de location", "Préambule"])])
async def test_le_titre_s_imprime_une_fois(debut, titres):
    await init_skills()
    reponse = await get_skills_registry().execute(
        "docx-pro", SkillExecuteRequest(prompt="Contrat", title="Contrat de location", context={"_demande_lue": True}), debut + SUITE)
    assert reponse.success, reponse.error
    d = Document(str(Path(get_skills_registry().output_dir) / reponse.file_name))
    assert [p.text for p in d.paragraphs if p.text in ("Contrat de location", "Préambule")] == titres
