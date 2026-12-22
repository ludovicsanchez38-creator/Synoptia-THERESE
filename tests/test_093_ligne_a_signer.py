"""0.93, Plateau (passe 4) : une ligne « Signature : » laisse la place de signer."""
from pathlib import Path

from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from docx import Document
from docx.enum.table import WD_ROW_HEIGHT_RULE
from docx.shared import Cm

TEXTE = """Le chantier fictif est terminé depuis le 18 décembre 2026, dans les conditions prévues au devis.

| Pour l’entreprise | Pour la résidence |
| --- | --- |
| Ada Fictive, gérante | Bob Inventé, syndic |
| Signature : | Signature : |

| Étape | Date |
| --- | --- |
| Signature du devis | 3 mars |
"""


async def test_la_place_de_signer():
    await init_skills()
    registre = get_skills_registry()
    rendu = await registre.execute("docx-pro", SkillExecuteRequest(prompt="Une attestation", title="Attestation"), TEXTE)
    signatures, etapes = Document(str(Path(registre.get_file(rendu.file_id).file_path))).tables
    assert abs(signatures.rows[2].height - Cm(2)) < Cm(0.1) and signatures.rows[2].height_rule == WD_ROW_HEIGHT_RULE.AT_LEAST
    assert signatures.rows[1].height is None and etapes.rows[1].height is None
