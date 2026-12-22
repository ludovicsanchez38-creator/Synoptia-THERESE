"""0.93, Plateau (passe 3) : un bon à remplir à la main perdait ses lignes d'écriture.

« Travaux demandés : » puis une ligne de soulignés : elle passait pour un
séparateur et disparaissait du Word comme du PDF. Données inventées."""
from io import BytesIO
from pathlib import Path

import pytest
from app.services.retouche.commun import blocs
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from app.services.skills.markdown_docx import ajouter_markdown
from docx import Document
from pypdf import PdfReader

LIGNE = "_" * 40
BON = f"## Bon\n\n**Travaux demandés :**\n\n{LIGNE}\n\n{LIGNE}\n\n___\n\nSignature du client et date de restitution du vélo"


@pytest.mark.parametrize("ligne", [LIGNE, "\\_" * 40])
def test_une_ligne_a_remplir_reste_dans_le_word(ligne):
    d = Document()
    ajouter_markdown(d, BON.replace(LIGNE, ligne))
    assert [p.text for p in d.paragraphs].count(LIGNE) == 2
    assert "___" not in [p.text for p in d.paragraphs], "trois soulignés séparent toujours deux parties"


async def test_une_ligne_a_remplir_reste_dans_le_pdf():
    await init_skills()
    reponse = await get_skills_registry().execute(
        "pdf-pro", SkillExecuteRequest(prompt="Bon", title="Bon de réparation", context={"_demande_lue": True}), BON)
    assert reponse.success, reponse.error
    chemin = Path(get_skills_registry().output_dir) / reponse.file_name
    lu = "".join(page.extract_text() for page in PdfReader(BytesIO(chemin.read_bytes())).pages)
    assert lu.count("_" * 30) >= 2


def test_la_retouche_lit_aussi_ces_lignes():
    assert [b.genre for b in blocs(BON)] == ["titre", "texte", "texte", "texte", "regle", "texte"]
