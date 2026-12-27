"""Une image mal déclarée ne doit pas faire refaire le document au gabarit."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from app.services.file_parser import _extract_docx, extract_text
from app.services.retouche.commun import NonRetouchable
from app.services.retouche.geste import retoucher
from docx import Document
from docx.shared import Cm
from lxml import etree
from PIL import Image

TYPES = "[Content_Types].xml"
TITRE = "Location du pressoir"
TEXTE = "La mise à disposition du pressoir est prévue pour 5 jours."
PRIX = "La caution s’élève à 320 €."


def _convention(source, declaration=None, fmt="PNG", *, signature=False):
    image = BytesIO()
    Image.new("RGB", (72, 30), "navy").save(image, format=fmt)
    document = Document()
    document.sections[0].header.paragraphs[0].add_run().add_picture(image, width=Cm(3))
    document.add_heading(TITRE, level=1)
    document.add_paragraph(TEXTE)
    document.add_paragraph(PRIX)
    document.sections[0].footer.paragraphs[0].text = "Atelier de la Loire"
    fichier = BytesIO()
    document.save(fichier)
    with ZipFile(fichier) as lu, ZipFile(source, "w", ZIP_DEFLATED) as copie:
        for nom in lu.namelist():
            contenu = lu.read(nom)
            if nom == TYPES:
                types = etree.fromstring(contenu)
                for element in list(types):
                    if element.get("ContentType") == "image/" + fmt.lower():
                        if declaration:
                            element.set("ContentType", declaration)
                        else:
                            types.remove(element)
                contenu = etree.tostring(types)
            copie.writestr(nom, contenu)
        if signature:
            copie.writestr("_xmlsignatures/sig1.xml", "<Signature/>")
    return image.getvalue()


@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_la_lecture_depuis_un_fichier_ou_un_flux(tmp_path, fmt):
    source = tmp_path / "convention.docx"
    _convention(source, fmt=fmt)
    original = source.read_bytes()
    assert extract_text(source) == "\n\n".join([TITRE, TEXTE, PRIX, "[Pied de page, section 1]\nAtelier de la Loire"])
    assert _extract_docx(BytesIO(original)) == "\n\n".join([TITRE, TEXTE, PRIX])
    assert source.read_bytes() == original


@pytest.mark.parametrize("declaration", [None, "image/gif", "application/octet-stream"])
@pytest.mark.parametrize("fmt", ["PNG", "JPEG"])
def test_la_copie_garde_le_bandeau_le_prix_et_la_photo(tmp_path, declaration, fmt):
    source, sortie = tmp_path / "convention.docx", tmp_path / "copie.docx"
    photo = _convention(source, declaration, fmt)
    original = source.read_bytes()
    contenu = "\n\n".join([TITRE, TEXTE, PRIX]).replace("5 jours", "7 jours")
    bilan = retoucher("docx", source, contenu, sortie, message="passe à 7 jours")
    assert len(bilan.modifies) == 1 and not (bilan.ajoutes or bilan.retires or bilan.perdus)
    assert source.read_bytes() == original
    copie = Document(sortie)
    assert [p.text for p in copie.paragraphs] == contenu.split("\n\n")
    assert copie.sections[0].footer.paragraphs[0].text == "Atelier de la Loire"
    assert len(copie.sections[0].header._element.xpath(".//w:drawing")) == 1
    assert [(p.content_type, p.blob) for p in copie.part.package.image_parts] == [("image/" + fmt.lower(), photo)]


def test_la_reparation_ne_signe_pas_a_la_place_de_la_personne(tmp_path):
    source, sortie = tmp_path / "convention.docx", tmp_path / "copie.docx"
    _convention(source, signature=True)
    original = source.read_bytes()
    with pytest.raises(NonRetouchable, match="signature électronique"):
        retoucher("docx", source, TITRE, sortie)
    assert not sortie.exists()
    assert source.read_bytes() == original


def test_la_couleur_du_titre_garde_aussi_la_photo(tmp_path):
    from app.services.retouche.recoloriage import demande_de_couleur, ecrire

    source, sortie = tmp_path / "convention.docx", tmp_path / "copie.docx"
    photo = _convention(source)
    original = source.read_bytes()
    demande = demande_de_couleur("Mets seulement les titres en vert")
    assert demande and demande.titres
    ecrire("docx", source, sortie, demande, retoucher)
    copie = Document(sortie)
    assert copie.paragraphs[0].runs[0].font.color.rgb is not None
    assert [(p.content_type, p.blob) for p in copie.part.package.image_parts] == [("image/png", photo)]
    assert source.read_bytes() == original


def test_la_declaration_particuliere_ne_masque_pas_la_photo(tmp_path):
    source, sortie = tmp_path / "convention.docx", tmp_path / "copie.docx"
    photo = _convention(source, "image/png")
    with ZipFile(BytesIO(source.read_bytes())) as lu, ZipFile(source, "w", ZIP_DEFLATED) as copie:
        for nom in lu.namelist():
            contenu = lu.read(nom)
            if nom == TYPES:
                types = etree.fromstring(contenu)
                etree.SubElement(types, types.tag.replace("}Types", "}Override"), PartName="/word/media/image1.png", ContentType="application/octet-stream")
                contenu = etree.tostring(types)
            copie.writestr(nom, contenu)
    retoucher("docx", source, "\n\n".join([TITRE, TEXTE, PRIX]).replace("5 jours", "7 jours"), sortie)
    assert [(p.content_type, p.blob) for p in Document(sortie).part.package.image_parts] == [("image/png", photo)]
