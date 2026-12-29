"""Le resserrement d'une fiche d'une page doit tenir compte des blancs pour signer."""
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.une_page import pages_estimees


@pytest.mark.parametrize(("titre", "champ", "nombre"), [
    ("École de danse", "Cours choisi", 28),
    ("Prêt de jumelles", "Accessoire remis", 31),
    ("Dépôt de partitions", "Recueil", 34),
])
def test_garder_les_deux_emplacements_au_resserrement(tmp_path, titre, champ, nombre):
    lignes = [f"{champ} {i} : ........" for i in range(nombre)]
    texte = "\n\n".join([f"# {titre}", *lignes, "Signature du client :", "Nom et signature :"])
    doc, avis = DocxSkill(tmp_path).composer(SkillParams(title=titre, content=texte, metadata={"_une_page": True}))
    assert avis is None and pages_estimees(doc) <= 0.95
    assert all(p.paragraph_format.space_after.cm >= 2 for p in doc.paragraphs[-2:])
    assert doc.styles["Normal"].font.size.pt >= 8

