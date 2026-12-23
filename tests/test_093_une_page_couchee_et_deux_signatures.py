"""0.93 (Plateau, passe 10) : « en paysage plutôt », « plus gros, la flèche », et la place des signatures d'une convention refaite. Données inventées."""
from pathlib import Path

import pytest
from app.services.retouche.geste import retoucher
from app.services.skills import get_skills_registry, init_skills
from app.services.skills.base import SkillExecuteRequest
from app.services.skills.demande_de_document import note_sur_l_aspect, poser_la_demande
from docx import Document
from docx.shared import Cm

AFFICHE = "# PARKING RÉSERVÉ\n\n## AUX CLIENTS\n\n→"


async def _word(messages: list[str], contenu: str, **champs):
    await init_skills()
    arguments = {"format": "docx", "content": contenu, **champs}
    poser_la_demande(arguments, messages)
    registre = get_skills_registry()
    contexte = {c: v for c, v in arguments.items() if c.startswith("_")}
    reponse = await registre.execute("docx-pro", SkillExecuteRequest(prompt="Panneau", title="Panneau", context=contexte), contenu)
    return Document(str(Path(registre.output_dir) / reponse.file_name)), arguments


async def test_une_affiche_se_couche():
    couche, arguments = await _word(["en paysage plutôt", "panneau parking"], AFFICHE, affiche=True)
    page = couche.sections[0]
    assert page.page_width > page.page_height
    note = note_sur_l_aspect(arguments, "en paysage plutôt")
    assert "la page en paysage" in note and "ne sait pas" not in note
    droite, _ = await _word(["une affiche avec un paysage de montagne"], AFFICHE, affiche=True)
    assert droite.sections[0].page_width < droite.sections[0].page_height


def test_ailleurs_que_dans_un_word_cela_se_dit_toujours():
    arguments = {"format": "pdf", "content": "# Parking"}
    poser_la_demande(arguments, ["en paysage"])
    assert "sans la couleur ni la taille" in note_sur_l_aspect(arguments, "en paysage")


async def test_un_word_joint_se_couche_aussi(tmp_path):
    d = Document()
    d.add_paragraph("Planning de l'atelier")
    d.save(tmp_path / "p.docx")
    bilan = retoucher("docx", tmp_path / "p.docx", "Planning de l'atelier", tmp_path / "s.docx", message="mets-le en paysage", comprise={"paysage": True})
    page = Document(str(tmp_path / "s.docx")).sections[0]
    assert page.page_width > page.page_height and bilan.en_clair() == "la page en paysage"


async def test_un_seul_passage_grandit():
    d, arguments = await _word(["plu gro la fleche", "fo une pankarte"], AFFICHE, affiche=True, a_colorer=[{"texte": "→", "plus_grand": True}])
    tailles = {p.text: max((r.font.size or p.style.font.size) for r in p.runs) for p in d.paragraphs if p.runs}
    temoin, _ = await _word(["fo une pankarte"], AFFICHE, affiche=True)
    avant = {p.text: max((r.font.size or p.style.font.size) for r in p.runs) for p in temoin.paragraphs if p.runs}
    assert 1.4 < (tailles["→"] / tailles["AUX CLIENTS"]) / (avant["→"] / avant["AUX CLIENTS"]) < 1.8 and tailles["AUX CLIENTS"].pt > 30, "elle grandit, et l'affiche se lit encore"
    assert "en plus grand" in note_sur_l_aspect(arguments, "plu gro la fleche")


@pytest.mark.parametrize(("tableau", "signatures"), [
    ("| Pour l’atelier | Pour la boutique |\n| --- | --- |\n|  |  |", True), ("| Le prêteur | L'emprunteuse |\n| --- | --- |", True),
    ("| Date | Heures | Nom |\n| --- | --- | --- |\n|  |  |  |\n|  |  |  |", False)])
async def test_la_place_de_deux_signatures_n_est_pas_un_en_tete(tableau, signatures):
    d, _ = await _word(["une convention"], f"# Convention\n\nFait à Riez.\n\n{tableau}")
    rangee = d.tables[0].rows[0]
    fond = rangee.cells[0]._tc.xpath(".//w:shd")
    assert (not fond and rangee.height >= Cm(1.9) and len(d.tables[0].rows) == 1) is signatures
