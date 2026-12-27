"""j-documents-001. Le logo arrive de la machine après la réponse du modèle."""

from base64 import b64encode
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import note_sur_l_aspect, poser_la_demande
from app.services.skills.docx_generator import DocxSkill
from app.services.skills.markdown_docx import render_markdown_docx
from app.services.skills.pptx_generator import PptxSkill
from app.services.skills.xlsx_generator import XlsxSkill
from app.services.user_profile import UserProfile, set_cached_profile
from docx import Document
from docx.oxml.ns import qn
from openpyxl import load_workbook
from PIL import Image, ImageFile
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

TEXTE = """# Atelier du port

## Les livres anciens

- Nettoyage et réparation du papier
- Reliure en cuir

## Les commandes

- Rendez-vous sur place
- Devis envoyé sous deux jours
"""
TABLEAU = """## Ventes
| Mois | Carnets | Livres | Total |
|---|---|---|---|
| Janvier | 42 | 20 | =SUM(B2:C2) |
| Février | 30 | 34 | =SUM(B3:C3) |
| Mars | 50 | 41 | =SUM(B4:C4) |

Graphique : courbe ; X = Mois ; Y = Carnets, Livres
"""


def _profil():
    flux = BytesIO()
    Image.new("RGB", (240, 80), "navy").save(flux, format="PNG")
    profil = UserProfile(name="Inès")
    profil.logo_png = b64encode(flux.getvalue()).decode("ascii")
    set_cached_profile(profil)
    return flux.getvalue()


def _verifier_word(chemin: Path | BytesIO):
    doc = Document(chemin)
    assert "Atelier du port" in " ".join(p.text for p in doc.paragraphs)
    section = doc.sections[0]
    images = section.header._element.findall(".//" + qn("wp:extent"))
    assert len(images) == 1
    largeur, hauteur = int(images[0].get("cx")), int(images[0].get("cy"))
    assert abs(largeur - 3 * hauteur) < 4
    assert 0 < hauteur < section.top_margin - section.header_distance


@pytest.mark.asyncio
async def test_word_dans_la_marge_et_dans_l_export(tmp_path):
    _profil()
    resultat = await DocxSkill(tmp_path).execute(SkillParams(title="Atelier du port", content=TEXTE))
    _verifier_word(resultat.file_path)
    export = tmp_path / "export.docx"
    render_markdown_docx(TEXTE, export)
    _verifier_word(export)


@pytest.mark.asyncio
async def test_excel_sans_deplacer_les_valeurs_ni_les_formules_et_avec_le_graphique(tmp_path):
    params = SkillParams(title="Ventes", content=TABLEAU)
    avant = (await XlsxSkill(tmp_path).execute(params)).file_path
    logo = _profil()
    apres = (await XlsxSkill(tmp_path).execute(params)).file_path
    feuille = load_workbook(apres).active
    assert list(feuille.values) == list(load_workbook(avant).active.values)
    assert feuille["D4"].value == "=SUM(B4:C4)"
    assert len(feuille._charts) == 1
    assert len(feuille._images) == 1
    ancre = feuille._images[0].anchor
    assert ancre._from.row == 1 and feuille["A2"].value is None
    assert 0 < ancre.ext.cy < feuille.row_dimensions[2].height * 12700
    with ZipFile(apres) as archive:
        assert archive.read("xl/media/image1.png") == logo


@pytest.mark.asyncio
async def test_powerpoint_sur_la_couverture_au_dessus_du_titre(tmp_path):
    logo = _profil()
    resultat = await PptxSkill(tmp_path).execute(SkillParams(title="Atelier du port", content=TEXTE))
    presentation = Presentation(resultat.file_path)
    premiere = presentation.slides[0]
    images = [f for f in premiere.shapes if f.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert len(images) == 1
    image = images[0]
    assert image.image.blob == logo
    assert image.top >= 0 and image.top + image.height < premiere.shapes.title.top
    assert abs(image.width - 3 * image.height) < 4
    assert len(presentation.slides) == 3


@pytest.mark.parametrize("fmt", ["docx", "xlsx", "pptx"])
def test_la_carte_annonce_le_logo_du_profil_sans_promettre_une_photo(fmt):
    _profil()
    demande = "Ajoute mon logo"
    carte = {"format": fmt, "content": TEXTE}
    poser_la_demande(carte, [demande])
    assert "logo du profil" in note_sur_l_aspect(carte, demande)
    assert "_aspect_inchange" not in carte
    note_sur_l_aspect(carte, "Ajoute une photo du port")
    assert "photo" in carte["_aspect_inchange"] or "images" in carte["_aspect_inchange"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("skill", "texte"), [(DocxSkill, TEXTE), (PptxSkill, TEXTE), (XlsxSkill, TABLEAU)])
async def test_le_code_du_modele_ne_recoit_pas_le_logo_mais_le_livrable_le_porte(tmp_path, monkeypatch, skill, texte):
    from app.services.skills import code_executor

    modele = (await skill(tmp_path).execute(SkillParams(title="Atelier du port", content=texte))).file_path
    logo = _profil()
    appels = []

    async def doublure(**arguments):
        appels.append(arguments)
        Path(arguments["output_path"]).write_bytes(modele.read_bytes())

    monkeypatch.setattr(code_executor, "execute_sandboxed", doublure)
    resultat = await skill(tmp_path).execute(SkillParams(title="Atelier du port", content="""```python
from docx import Document
doc = Document()
doc.add_paragraph("Atelier du port")
doc.save(output_path)
```"""))
    assert not resultat.gabarit_standard and len(appels) == 1
    assert b64encode(logo).decode("ascii") not in repr(appels)
    with ZipFile(resultat.file_path) as archive:
        assert len([n for n in archive.namelist() if "/media/" in n and archive.read(n) == logo]) == 1
    if skill == XlsxSkill:
        classeur = load_workbook(resultat.file_path)
        assert len(classeur.active._charts) == 1
        assert list(classeur.active.values) == list(load_workbook(modele).active.values)


@pytest.mark.asyncio
async def test_export_word_a_froid_depuis_documents(client):
    from app.services.skills import close_skills, init_skills

    logo = b64encode(_profil()).decode("ascii")
    assert (await client.post("/api/config/profile", json={"name": "Inès", "logo": logo})).status_code == 200
    await init_skills()
    try:
        doc = (await client.post("/api/documents", json={"title": "Atelier du port", "brief": "Livres"})).json()
        chemin = f"/api/documents/{doc['id']}"
        section = (await client.post(f"{chemin}/sections", json={"title": "Livres", "order": 10, "brief": "", "depth": 0})).json()
        await client.patch(f"/api/documents/sections/{section['id']}", json={"content": TEXTE})
        set_cached_profile(None)
        fichier = await client.get(f"{chemin}/export?format=docx")
        assert fichier.status_code == 200
        copie = await client.get(fichier.json()["download_url"])
        assert copie.status_code == 200
        _verifier_word(BytesIO(copie.content))
    finally:
        await close_skills()


@pytest.mark.asyncio
async def test_export_word_a_froid_depuis_une_conversation(client):
    from app.models.database import get_session_context
    from app.models.entities import Message
    from app.services.skills import close_skills, init_skills

    logo = b64encode(_profil()).decode("ascii")
    assert (await client.post("/api/config/profile", json={"name": "Inès", "logo": logo})).status_code == 200
    identifiant = (await client.post("/api/chat/conversations", json={"title": "Atelier du port"})).json()["id"]
    async with get_session_context() as session:
        session.add(Message(conversation_id=identifiant, role="assistant", content=TEXTE))
        await session.commit()
    await init_skills()
    try:
        set_cached_profile(None)
        fichier = await client.get(f"/api/chat/conversations/{identifiant}/export?format=docx")
        assert fichier.status_code == 200
        copie = await client.get(fichier.json()["download_url"])
        assert copie.status_code == 200
        _verifier_word(BytesIO(copie.content))
    finally:
        await close_skills()


def test_recolorier_le_word_joint_garde_son_propre_logo(tmp_path):
    from app.services.retouche.couleurs import recolorer

    _profil()
    autre = BytesIO()
    Image.new("RGB", (36, 36), "orange").save(autre, format="PNG")
    document = Document()
    document.add_heading("Partenaire", 0)
    document.sections[0].header.paragraphs[0].add_run().add_picture(autre)
    source, copie = tmp_path / "source.docx", tmp_path / "copie.docx"
    document.save(source)
    avant = source.read_bytes()
    recolorer("docx", source, copie, ["2E7D4F"])
    assert source.read_bytes() == avant
    with ZipFile(copie) as archive:
        assert [archive.read(n) for n in archive.namelist() if "/media/" in n] == [autre.getvalue()]


@pytest.mark.asyncio
async def test_le_logo_transparent_reste_visible_sur_la_couverture_sombre(tmp_path):
    flux = BytesIO()
    image = Image.new("RGBA", (180, 85))
    image.paste("#143053", (10, 10, 70, 65))
    image.save(flux, format="PNG")
    profil = UserProfile(name="Inès")
    profil.logo_png = b64encode(flux.getvalue()).decode("ascii")
    set_cached_profile(profil)
    resultat = await PptxSkill(tmp_path).execute(SkillParams(title="Atelier du port", content=TEXTE))
    formes = list(Presentation(resultat.file_path).slides[0].shapes)
    logo = next(f for f in formes if f.shape_type == MSO_SHAPE_TYPE.PICTURE)
    assert logo.image.blob == flux.getvalue()
    support = formes[formes.index(logo) - 1]
    assert support.top < logo.top and support.left < logo.left
    assert support.top + support.height > logo.top + logo.height
    assert support.left + support.width > logo.left + logo.width
    assert str(support.fill.fore_color.rgb) == "FFFFFF"


def test_un_logo_blanc_transparent_se_lit_sur_le_papier_sans_modifier_le_profil(tmp_path):
    flux = BytesIO()
    marque = Image.new("RGBA", (90, 60))
    marque.paste("white", (15, 15, 65, 45))
    marque.save(flux, format="PNG")
    profil = UserProfile(name="Inès")
    profil.logo_png = b64encode(flux.getvalue()).decode("ascii")
    set_cached_profile(profil)
    chemin = tmp_path / "contraste.docx"
    render_markdown_docx(TEXTE, chemin)
    with ZipFile(chemin) as archive:
        lecteur = ImageFile.Parser()
        lecteur.feed(archive.read("word/media/image1.png"))
    with lecteur.close() as image:
        logo = image.convert("RGBA")
    papier = Image.new("RGBA", logo.size, "white")
    papier.alpha_composite(logo)
    assert papier.getpixel((40, 30)) == (255, 255, 255, 255)
    assert max(papier.getpixel((5, 5))[:3]) < 100
    assert profil.logo_png == b64encode(flux.getvalue()).decode("ascii")


@pytest.mark.parametrize("fmt", ["docx", "xlsx", "pptx"])
def test_la_carte_distingue_la_photo_et_le_logo_dans_une_meme_demande(fmt):
    _profil()
    demande = "Ajoute mon logo et une photo du port"
    carte = {"format": fmt, "content": TEXTE}
    poser_la_demande(carte, [demande])
    assert "logo du profil" in note_sur_l_aspect(carte, demande)
    assert "photo" in carte["_aspect_inchange"]
    assert "logo" not in carte["_aspect_inchange"]
