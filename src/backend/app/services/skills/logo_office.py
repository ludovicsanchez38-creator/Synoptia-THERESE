"""Le logo des créations Office, posé localement hors du code du modèle."""

from base64 import b64decode
from io import BytesIO
from pathlib import Path
from typing import Any

from app.services.user_profile import get_cached_profile
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Mm, Pt
from openpyxl import Workbook, load_workbook
from openpyxl.drawing.image import Image as ImageExcel
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.utils.units import pixels_to_EMU
from PIL import Image, ImageStat
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE


def _logo() -> bytes | None:
    profil = get_cached_profile()
    if not profil or not profil.logo_png:
        return None
    return b64decode(profil.logo_png, validate=True)


def _dimensions(logo: bytes, largeur: float, hauteur: float) -> tuple[int, int]:
    with Image.open(BytesIO(logo), formats=["PNG"]) as image:
        facteur = min(largeur / image.width, hauteur / image.height)
        return max(1, round(image.width * facteur)), max(1, round(image.height * facteur))


def logo_word(document: Any) -> bool:
    """Dans la marge, y compris si le gabarit vient de resserrer une affiche."""
    logo = _logo()
    if not logo:
        return False
    section = document.sections[0]
    section.header_distance = Mm(4)
    place = max(Mm(4), (section.top_margin or Mm(20)) - Mm(8))
    largeur, hauteur = _dimensions(logo, Mm(40), min(Mm(12), place))
    entete = section.first_page_header if section.different_first_page_header_footer else section.header
    ligne = entete.paragraphs[0]
    if ligne.text or ligne.runs:
        ligne = entete.add_paragraph()
    ligne.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    ligne.paragraph_format.space_before = ligne.paragraph_format.space_after = Pt(0)
    ligne.paragraph_format.line_spacing = 1.0
    run = ligne.add_run()
    run.font.size = Pt(1)
    run.add_picture(BytesIO(logo), width=largeur, height=hauteur)
    return True


def logo_powerpoint(presentation: Any) -> bool:
    """Sur la couverture, hors du titre et sans diapositive supplémentaire."""
    logo = _logo()
    if not logo or not presentation.slides:
        return False
    couverture = presentation.slides[0]
    haut = min((f.top for f in couverture.shapes if f.has_text_frame and f.text.strip()), default=Mm(30))
    largeur, hauteur = _dimensions(logo, Mm(54), min(Mm(20), max(Mm(5), haut - Mm(6))))
    x = presentation.slide_width - largeur - Mm(12)
    y = min(Mm(10), max(0, (haut - hauteur) // 2))
    # Un logo bleu et transparent devenait illisible sur le fond marine.
    # Le support reste derrière l'image sans changer un pixel du logo.
    with Image.open(BytesIO(logo), formats=["PNG"]) as image:
        alpha = image.getchannel("A") if "A" in image.getbands() else None
        if alpha is not None and alpha.histogram()[255] < image.width * image.height:
            clair = ImageStat.Stat(image.convert("L"), mask=alpha).mean[0] > 170
            bord = min(Mm(2), y)
            support = couverture.shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, x - bord, y - bord, largeur + 2 * bord, hauteur + 2 * bord,
            )
            support.fill.solid()
            support.fill.fore_color.rgb = RGBColor.from_string("0B1226" if clair else "FFFFFF")
            support.line.fill.background()
            support.shadow.inherit = False
    couverture.shapes.add_picture(BytesIO(logo), x, y, width=largeur, height=hauteur)
    return True


def _poser_dans_la_feuille(feuille: Any, logo: bytes) -> None:
    # La ligne 2 est libre sous le titre du gabarit. Un classeur du code
    # peut avoir ses données dès A2. Ne jamais les déplacer ni les couvrir.
    ligne = 2
    if any(c.value is not None for c in feuille[2]) or feuille.row_dimensions[2].hidden:
        ligne = feuille.max_row + 1
    largeur, hauteur = _dimensions(logo, 135, 44)
    dimension = feuille.row_dimensions[ligne]
    dimension.height = max(dimension.height or 0, (hauteur + 10) * 0.75)
    image = ImageExcel(BytesIO(logo))
    image.anchor = OneCellAnchor(
        _from=AnchorMarker(col=0, row=ligne - 1, colOff=pixels_to_EMU(4), rowOff=pixels_to_EMU(5)),
        ext=XDRPositiveSize2D(pixels_to_EMU(largeur), pixels_to_EMU(hauteur)),
    )
    feuille.add_image(image)


def logo_excel(source: Workbook | Path) -> None:
    """Gabarit en mémoire ou classeur neuf du code, après contrôle des formules."""
    logo = _logo()
    if not logo:
        return
    classeur = load_workbook(source, rich_text=True) if isinstance(source, Path) else source
    for feuille in classeur.worksheets:
        if feuille.sheet_state == "visible":
            _poser_dans_la_feuille(feuille, logo)
    if isinstance(source, Path):
        flux = BytesIO()
        classeur.save(flux)
        source.write_bytes(flux.getvalue())
