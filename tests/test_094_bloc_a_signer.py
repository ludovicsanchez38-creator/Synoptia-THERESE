"""Un titre suivi d'une ligne à signer dans la même section ne réserve rien de plus."""
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill


@pytest.mark.parametrize(("titre", "reperes", "ligne"), [
    ("Reliure", ["Nom", "Ville", "Date"], "Signature du relieur :"),
    ("Orfèvrerie", ["Lieu", "Pièce", "Métal", "Date"], "Nom et signature :"),
    ("Sérigraphie", ["Édition", "Tirage", "Site", "Date", "Visa"], "Signature :"),
])
def test_un_blanc_par_bloc(tmp_path, titre, reperes, ligne):
    texte = "\n\n".join([f"# {titre}", "## Signature de l’atelier", *(r + " : ........" for r in reperes), ligne,
                         "## Signature du déposant", "Lieu : ........", "## Propriétaire", "Signature :"])
    doc, _ = DocxSkill(tmp_path).composer(SkillParams(title=titre, content=texte))
    libres = [p.text for p in doc.paragraphs if p.paragraph_format.space_after and p.paragraph_format.space_after.cm >= 2]
    assert libres == [ligne, "Signature du déposant", "Signature :"]


@pytest.mark.parametrize("titre", ["Dépôt de reliures", "Prêt de bracelets", "Remise des affiches"])
def test_le_nom_reste_sur_la_page_de_la_signature(tmp_path, titre):
    texte = (f"# {titre}\n\n## Signatures\n\nPropriétaire\n\nIdentité : ............\n\nSignature :\n\n"
             "Responsable de l’atelier\n\nNom et signature :")
    doc, _ = DocxSkill(tmp_path).composer(SkillParams(title=titre, content=texte))
    assert all(p.paragraph_format.keep_with_next for p in doc.paragraphs[2:4])
    assert [p.text for p in doc.paragraphs[2:4]] == ["Propriétaire", "Identité : ............"]
