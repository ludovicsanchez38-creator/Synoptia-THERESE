"""La place pour signer un papier reste libre, y compris hors d'un tableau."""
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.docx_generator import DocxSkill


@pytest.mark.parametrize(("titre", "debut", "fin"), [
    ("Prêt de violon", "**Signature du musicien**", "**Signature de la luthière**"),
    ("Retour d'échantillons", "## Signature du styliste\n\nSignature précédée de la mention « Bon pour accord » :", "Nom et signature :"),
    ("Dépôt de cadres", "Signature :", "Date et signature du galeriste :"),
])
def test_place_pour_deux_signataires(tmp_path, titre, debut, fin):
    texte = f"# {titre}\n\nObjet remis en bon état.\n\n{debut}\n\n\n\n\n\n## Atelier\n\n{fin}"
    doc, _ = DocxSkill(tmp_path).composer(SkillParams(title=titre, content=texte))
    libres = [p for p in doc.paragraphs if p.paragraph_format.space_after and p.paragraph_format.space_after.cm >= 2]
    assert [p.text for p in libres] == [debut.splitlines()[-1].strip("*").replace("« ", "«\xa0").replace(" »", "\xa0»"), fin.strip("*")]


def test_une_signature_electronique_n_est_pas_un_emplacement(tmp_path):
    texte = "# Contrat\n\nSignature électronique obligatoire.\n\nLa signature de ce contrat vaut accord."
    doc, _ = DocxSkill(tmp_path).composer(SkillParams(title="Contrat", content=texte))
    assert not any(p.paragraph_format.space_after and p.paragraph_format.space_after.cm >= 2 for p in doc.paragraphs)
