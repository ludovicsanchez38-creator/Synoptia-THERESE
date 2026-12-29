"""Les noms d’une colonne et les mêmes mots dans une phrase."""
import pytest
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import poser_la_demande
from app.services.skills.docx_generator import DocxSkill


@pytest.mark.parametrize(("demande", "nom", "autre"), [
    ("Les noms des reliures en rouge", "Toile", "Cuir"),
    ("Colore les intitulés en rouge", "Collier", "Pendentif"),
    ("En rouge le nom de chaque tirage", "Papier", "Tissu"),
])
@pytest.mark.parametrize("partout", [True, False])
def test_la_couleur_d_un_nom_dans_un_tableau(tmp_path, demande, nom, autre, partout):
    texte = (f"# Tarifs\n\n| Article | Prix |\n|---|---|\n| {nom} | 42 € |\n| {autre} | 37 € |\n\n"
             f"Renseignez-vous sur notre choix de {nom.lower()}.")
    arguments = {"format": "docx", "content": texte, "a_colorer": [{"texte": t, "couleur": "rouge"} for t in (nom, autre)]}
    poser_la_demande(arguments, [demande + (", partout dans le document" if partout else "")])
    doc, _ = DocxSkill(tmp_path).composer(SkillParams(title="Tarifs", content=texte, metadata=arguments))
    rouge = arguments["_style_demande"]["mots"][0]["couleur"]
    for ligne in doc.tables[0].rows[1:]:
        assert str(ligne.cells[0].paragraphs[0].runs[0].font.color.rgb) == rouge
    phrase = next(p for p in doc.paragraphs if "Renseignez" in p.text)
    assert any(str(r.font.color.rgb) == rouge for r in phrase.runs) == partout
