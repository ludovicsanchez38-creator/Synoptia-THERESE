"""
THERESE v2 - Conversion Markdown -> DOCX déterministe (BUG-135).

Chemin d'export des documents de l'Atelier documentaire et des conversations.
Contrairement au pipeline LLM (CodeGenSkill/DocxSkill), ce convertisseur :
- ne supprime JAMAIS de contenu : les blocs ``` clôturés sont rendus en
  préformaté, une fence orpheline ne tronque pas la suite du document ;
- n'exécute jamais de code présent dans le document (un bloc ```python```
  est du contenu, pas un générateur) ;
- pose la langue de correction fr-FR (docDefaults + style Normal), au lieu
  du en-US hérité du template python-docx.
"""

import re
from pathlib import Path

from app.services.export_profile import ExportProfile
from docx import Document
from docx.document import Document as DocumentObject
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph

from .markdown_table import cellules_markdown

# Segments inline **gras**, *italique*, `code` - tout le reste (y compris les
# * ou ` non appariés) est ajouté tel quel, jamais jeté.
_INLINE_PATTERN = re.compile(r"(\*\*.+?\*\*|\*[^*\n]+?\*|`[^`\n]+?`)")
# B-195 : caracteres refuses par XML 1.0 (donc par lxml, sous python-docx).
# Tabulation, saut de ligne et retour chariot restent licites et sont
# volontairement absents de la classe - les neutraliser serait une perte
# gratuite, tout comme DEL (U+007F), qui est valide.
_CONTROLES_HORS_XML = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]"
)
_TABLE_SEPARATOR = re.compile(r"^\|?[\s\-:|]+\|?\s*$")
_HR_PATTERN = re.compile(r"^(-{3,}|\*{3,}|_{3,})\s*$")
_LISTE_NUMEROTEE = re.compile(r"^(\d{1,9})\.\s+(.+)$")
_DEBUT_BLOC = re.compile(r"^(?:#{1,6}\s|[>+*-]\s|\d{1,9}[.)]\s|```)")


def nettoyer_controles_xml(texte: str) -> str:
    """Retire les caracteres que XML 1.0 interdit (B-195).

    Un seul caractere de controle colle dans une section - un BEL venu d'un
    terminal, invisible a l'ecran - faisait echouer TOUT l'export Word du
    document sur un « All strings must be XML compatible » leve par lxml,
    et la route repondait « reessaie » a un import qui ne pouvait jamais
    aboutir. On neutralise a l'ecriture du .docx, jamais le texte utile.
    """
    return _CONTROLES_HORS_XML.sub("", texte)


def render_markdown_docx(
    markdown: str, output_path: Path, profile: ExportProfile | None = None
) -> None:
    """Rend un document Markdown complet en .docx. Le profil d'export
    (chantier 5) pilote langue, polices, couleurs, footer et marges - ses
    DÉFAUTS reproduisent la charte Synoptia historique (fr-FR, Calibri 11)."""
    profile = profile or ExportProfile()
    markdown = nettoyer_controles_xml(markdown)
    doc = Document()
    _setup_styles(doc, profile)
    _set_language(doc, profile.language)
    _apply_margins(doc, profile)
    _render_blocks(doc, markdown, profile)
    _add_footer(doc, profile)
    doc.save(str(output_path))


def _color(hex_value: str) -> RGBColor:
    return RGBColor.from_string(hex_value.lstrip("#"))


def _apply_margins(doc: DocumentObject, profile: ExportProfile) -> None:
    m = profile.margins_cm
    for section in doc.sections:
        section.top_margin = Cm(m.top)
        section.bottom_margin = Cm(m.bottom)
        section.left_margin = Cm(m.left)
        section.right_margin = Cm(m.right)


def _set_language(doc: DocumentObject, lang: str) -> None:
    """Pose w:lang sur les docDefaults ET le style Normal (correction Word)."""
    rpr_defaults = doc.styles.element.findall(
        f"{qn('w:docDefaults')}/{qn('w:rPrDefault')}/{qn('w:rPr')}"
    )
    targets = list(rpr_defaults)
    targets.append(doc.styles["Normal"].element.get_or_add_rPr())
    for rpr in targets:
        for existing in rpr.findall(qn("w:lang")):
            rpr.remove(existing)
        lang_el = rpr.makeelement(qn("w:lang"), {})
        lang_el.set(qn("w:val"), lang)
        lang_el.set(qn("w:eastAsia"), lang)
        rpr.append(lang_el)


def ajouter_markdown(
    doc: DocumentObject,
    markdown: str,
    profile: ExportProfile | None = None,
    *,
    titre_deja_pose: bool = False,
) -> None:
    """Rend des blocs Markdown dans un document déjà ouvert (0.91).

    Sert au repli Word du chat (`DocxSkill`), qui gardait son propre
    analyseur « simplifié » : tableaux collés par tabulation, « --- » et
    astérisques imprimés en clair (testeurs du 06/12). Ne pose ni styles,
    ni marges, ni pied de page : l'appelant garde les siens. Le profil sert
    au seul titre héros ; on n'y lit jamais le profil d'export de l'Atelier.

    `titre_deja_pose` : l'appelant a déjà écrit le titre du document, un
    premier `# ` devient alors un titre de niveau 1 et non un second héros.
    """
    _render_blocks(
        doc,
        nettoyer_controles_xml(markdown),
        profile or ExportProfile(),
        first_h1_done=titre_deja_pose,
    )


def texte_de_titre(texte: str) -> str:
    """Titre Markdown sans ses marques de gras (`## **Prix**` -> `Prix`).

    Un titre est déjà en gras : les astérisques ne sont que du bruit, et
    Word les imprimait tels quels (0.91).
    """
    texte = texte.strip()
    trouve = re.fullmatch(r"(\*\*|__)(.+?)\1", texte)
    if trouve:
        texte = trouve.group(2).strip()
    return re.sub(r"\*\*(.+?)\*\*", r"\1", texte)


def _render_blocks(
    doc: DocumentObject,
    markdown: str,
    profile: ExportProfile,
    *,
    first_h1_done: bool = False,
) -> None:
    """Machine à états ligne par ligne - aucune branche ne jette de contenu."""
    in_code = False
    table_buffer: list[str] = []
    id_liste = None

    lignes = markdown.split("\n")
    fin_tableau = 0
    for position, raw in enumerate(lignes):
        if position < fin_tableau:
            continue
        line = raw.strip()

        if in_code:
            if line.startswith("```"):
                in_code = False
            else:
                _add_preformatted(doc, raw)
            continue

        if not line.startswith("|"):
            _flush_table(doc, table_buffer)

        if not line:
            continue

        element_numerote = _LISTE_NUMEROTEE.match(line)
        if element_numerote is None:
            id_liste = None

        if line.startswith("```"):
            # Fence ouvrante : le contenu sera rendu préformaté. Si elle n'est
            # jamais refermée, TOUT le reste sort en préformaté (zéro perte).
            in_code = True
            continue

        if (
            position + 1 < len(lignes)
            and _ligne_de_tableau(line)
            and _separe_entete(line, lignes[position + 1])
        ):
            _flush_table(doc, table_buffer)
            fin_tableau = position + 2
            while fin_tableau < len(lignes) and _ligne_de_tableau(lignes[fin_tableau].strip()):
                fin_tableau += 1
            _flush_table(doc, [ligne.strip() for ligne in lignes[position:fin_tableau]])
        elif line.startswith("|"):
            table_buffer.append(line)
        elif line.startswith("#### "):
            doc.add_heading(texte_de_titre(line[5:]), level=4)
        elif line.startswith("### "):
            doc.add_heading(texte_de_titre(line[4:]), level=3)
        elif line.startswith("## "):
            doc.add_heading(texte_de_titre(line[3:]), level=2)
        elif line.startswith("# "):
            if first_h1_done:
                doc.add_heading(texte_de_titre(line[2:]), level=1)
            else:
                # Premier # = titre principal du document (style hero), les
                # suivants redeviennent des Heading 1 ordinaires.
                para = doc.add_heading(texte_de_titre(line[2:]), level=0)
                _style_title(para, profile)
                first_h1_done = True
        elif _HR_PATTERN.match(line):
            continue  # séparateur horizontal : pas de texte littéral
        elif line.startswith("> "):
            para = doc.add_paragraph()
            _add_formatted_text(para, line[2:])
            for run in para.runs:
                run.italic = True
        elif line.startswith("- ") or line.startswith("* "):
            para = doc.add_paragraph(style="List Bullet")
            _add_formatted_text(para, line[2:])
        elif element_numerote is not None:
            para = doc.add_paragraph(style="List Number")
            if id_liste is None:
                id_liste = _nouvelle_liste_numerotee(doc, int(element_numerote[1]))
            numerotation = para._p.get_or_add_pPr().get_or_add_numPr()
            numerotation.get_or_add_ilvl().val = 0
            numerotation.get_or_add_numId().val = id_liste
            _add_formatted_text(para, element_numerote[2])
        else:
            para = doc.add_paragraph()
            _add_formatted_text(para, line)

    _flush_table(doc, table_buffer)


def _ligne_de_tableau(ligne: str) -> bool:
    return ligne.startswith("|") or (
        "|" in ligne and not _DEBUT_BLOC.match(ligne) and len(cellules_markdown(ligne)) > 1
    )


def _separe_entete(entete: str, ligne: str) -> bool:
    cellules = cellules_markdown(ligne)
    return len(cellules) == len(cellules_markdown(entete)) and all(
        re.fullmatch(r":?-+:?", cellule) for cellule in cellules
    )


def _nouvelle_liste_numerotee(doc: DocumentObject, debut: int) -> int:
    """Reprend la mise en forme du style Word avec un compteur par liste."""
    numerotation = doc.part.numbering_part.element
    style = doc.styles["List Number"].element
    id_modele = int(style.xpath("./w:pPr/w:numPr/w:numId/@w:val")[0])
    modele = numerotation.num_having_numId(id_modele)
    liste = numerotation.add_num(modele.abstractNumId.val)
    liste.add_lvlOverride(0).add_startOverride(debut)
    return int(liste.numId)


def _flush_table(doc: DocumentObject, buffer: list[str]) -> None:
    """Rend un groupe de lignes Markdown en vrai tableau Word.

    Avec une ligne de séparation en 2e position, la 1re ligne est l'en-tête
    (en gras), avec ou sans barres latérales. Sans elle (0.91, devis de
    Camille), un groupe d'au moins deux lignes bordées, chacune de deux
    cellules ou plus, reste un tableau sans en-tête. Une
    ligne isolée reste un paragraphe. Le gras, l'italique et le code des
    cellules sont interprétés partout, en-tête compris : les astérisques
    ne s'impriment plus (« **Total** », testeurs du 06/12).
    """
    if not buffer:
        return
    rows = list(buffer)
    buffer.clear()

    avec_entete = len(rows) >= 2 and bool(_TABLE_SEPARATOR.match(rows[1]))
    lignes = [cellules_markdown(r) for r in rows if not _TABLE_SEPARATOR.match(r)]
    if not lignes:
        return
    if not avec_entete and (len(lignes) < 2 or any(len(c) < 2 for c in lignes)):
        for cellules in lignes:
            para = doc.add_paragraph()
            _add_formatted_text(para, "\t".join(cellules))
        return

    # Largeur = ligne la plus large (revue 10/07 : borner au nombre de
    # colonnes de l'en-tête perdait silencieusement les cellules
    # excédentaires du corps - zéro perte, quitte à padder l'en-tête).
    ncols = max(len(c) for c in lignes)
    table = doc.add_table(rows=0, cols=ncols)
    table.style = "Table Grid"
    for indice, cellules in enumerate(lignes):
        row = table.add_row()
        for j in range(ncols):
            paragraphe = row.cells[j].paragraphs[0]
            _add_formatted_text(paragraphe, cellules[j] if j < len(cellules) else "")
            if avec_entete and indice == 0:
                for run in paragraphe.runs:
                    run.bold = True


def _add_preformatted(doc: DocumentObject, text: str) -> None:
    para = doc.add_paragraph()
    para.paragraph_format.space_after = Pt(0)
    run = para.add_run(text)
    run.font.name = "Consolas"
    run.font.size = Pt(10)


def _add_formatted_text(para: Paragraph, text: str) -> None:
    """Inline **gras**/*italique*/`code`. Les segments hors motifs (dont les
    * et ` non appariés) sont ajoutés tels quels : rien n'est jeté."""
    pos = 0
    for m in _INLINE_PATTERN.finditer(text):
        if m.start() > pos:
            para.add_run(text[pos : m.start()])
        part = m.group(0)
        if part.startswith("**"):
            run = para.add_run(part[2:-2])
            run.bold = True
        elif part.startswith("*"):
            run = para.add_run(part[1:-1])
            run.italic = True
        else:
            run = para.add_run(part[1:-1])
            run.font.name = "Consolas"
            run.font.size = Pt(10)
        pos = m.end()
    if pos < len(text):
        para.add_run(text[pos:])


def _setup_styles(doc: DocumentObject, profile: ExportProfile) -> None:
    """Styles pilotés par le profil d'export (défauts = charte Synoptia)."""
    styles = doc.styles

    normal = styles["Normal"]
    normal.font.name = profile.body_font
    normal.font.size = Pt(profile.body_size_pt)
    normal.font.color.rgb = _color(profile.body_color)
    normal.paragraph_format.space_after = Pt(10)
    normal.paragraph_format.line_spacing = 1.15

    heading_specs = {
        "Heading 1": (24, profile.heading_color, 24, 12),
        "Heading 2": (18, profile.h2_color, 18, 8),
        "Heading 3": (14, profile.heading_color, 14, 6),
        "Heading 4": (12, profile.heading_color, 12, 6),
    }
    for name, (size, color, before, after) in heading_specs.items():
        if name in styles:
            style = styles[name]
            style.font.name = profile.heading_font
            style.font.size = Pt(size)
            style.font.bold = True
            style.font.color.rgb = _color(color)
            style.paragraph_format.space_before = Pt(before)
            style.paragraph_format.space_after = Pt(after)


def _style_title(para: Paragraph, profile: ExportProfile) -> None:
    for run in para.runs:
        run.font.name = profile.heading_font
        run.font.size = Pt(28)
        run.font.bold = True
        run.font.color.rgb = _color(profile.title_color)


def _add_footer(doc: DocumentObject, profile: ExportProfile) -> None:
    if not profile.footer_text:
        return
    section = doc.sections[-1]
    footer = section.footer
    footer.is_linked_to_previous = False
    para = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = para.add_run(profile.footer_text)
    run.font.size = Pt(9)
