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
from app.services.style_document import Palette, contraste, melange
from docx import Document
from docx.document import Document as DocumentObject
from docx.enum.table import WD_ALIGN_VERTICAL, WD_ROW_HEIGHT_RULE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Emu, Pt, RGBColor
from docx.table import _Cell
from docx.text.paragraph import Paragraph

from .logo_office import logo_word
from .markdown_table import cellules_markdown, rang_complet
from .marques_document import (
    SEPARATEUR,
    est_un_saut_de_page,
    montants_insecables,
    positions_des_sauts,
    rendre_les_lignes_a_remplir,
)

# Segments inline **gras**, *italique*, `code` - tout le reste (y compris les
# * ou ` non appariés) est ajouté tel quel, jamais jeté.
# « 3*4 m, soit 2*6 m² » s'écrivait « 34 m, soit 26 m² » (0.94) : l'étoile d'une multiplication n'ouvre pas un italique.
_INLINE_PATTERN = re.compile(r"(\*\*.+?\*\*|(?<![\w*])\*(?=[^\s*])[^*\n]*?(?<=[^\s*])\*(?![\w*])|~~(?=\S)[^~\n]+?(?<=\S)~~|`[^`\n]+?`)")
# B-195 : caracteres refuses par XML 1.0 (donc par lxml, sous python-docx).
# Tabulation, saut de ligne et retour chariot restent licites et sont
# volontairement absents de la classe - les neutraliser serait une perte
# gratuite, tout comme DEL (U+007F), qui est valide.
_CONTROLES_HORS_XML = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]"
)
#: « |---|---| ». Au moins un tiret : « | | | » est une ligne à remplir à la main, pas une séparation (0.94).
_TABLE_SEPARATOR = re.compile(r"^\|?[\s:|]*-[\s\-:|]*\|?\s*$")
_HR_PATTERN = re.compile(rf"^{SEPARATEUR}\s*$")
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
    logo_word(doc)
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
    palette: Palette | None = None,
) -> None:
    """Rend des blocs Markdown dans un document déjà ouvert (0.91).

    Sert au repli Word du chat (`DocxSkill`), qui gardait son propre
    analyseur « simplifié » : tableaux collés par tabulation, « --- » et
    astérisques imprimés en clair (testeurs du 06/12). Ne pose ni styles,
    ni marges, ni pied de page : l'appelant garde les siens. Le profil sert
    au seul titre héros ; on n'y lit jamais le profil d'export de l'Atelier.

    `titre_deja_pose` : l'appelant a déjà écrit le titre du document, un
    premier `# ` devient alors un titre de niveau 1 et non un second héros.
    `palette` (0.93) : les couleurs du document ; ses tableaux et encadrés
    sont alors composés. Sans elle, rien ne change (exports de l'Atelier).
    """
    _render_blocks(
        doc,
        rendre_les_lignes_a_remplir(nettoyer_controles_xml(markdown)),
        profile or ExportProfile(),
        first_h1_done=titre_deja_pose,
        palette=palette,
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
    # 0.93 : « Bienvenue à Banon ! » ne laisse plus son « ! » seul à la ligne.
    texte = re.sub(r" (?=[!?;:»]($|\s))", "\u00a0", texte)
    return re.sub(r"\*\*(.+?)\*\*", r"\1", texte)


def _poser_le_titre(doc: DocumentObject, texte: str, niveau: int) -> Paragraph:
    """« Couleur : ~~45 €~~ 35 € », « *Carte* des vins » : un titre garde son prix barré et son italique, jamais leurs marques."""
    texte = montants_insecables(texte_de_titre(texte))
    if not re.search(r"~~\S|(?<!\w)\*\S|`\S", texte):
        simple: Paragraph = doc.add_heading(texte, level=niveau)
        return simple
    titre: Paragraph = doc.add_heading("", level=niveau)
    _add_formatted_text(titre, texte)
    return titre


def _render_blocks(
    doc: DocumentObject,
    markdown: str,
    profile: ExportProfile,
    *,
    first_h1_done: bool = False,
    palette: Palette | None = None,
) -> None:
    """Machine à états ligne par ligne - aucune branche ne jette de contenu."""
    in_code = False
    table_buffer: list[str] = []
    id_liste = None

    lignes = markdown.split("\n")
    sauts = positions_des_sauts(lignes)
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
            _flush_table(doc, table_buffer, palette)

        if not line:
            continue

        if est_un_saut_de_page(line):
            # 0.93 : la marque annoncée au modèle ; elle ne s'imprime jamais.
            if position in sauts:
                _saut_de_page(doc)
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
            _flush_table(doc, table_buffer, palette)
            fin_tableau = position + 2
            while fin_tableau < len(lignes) and _ligne_de_tableau(lignes[fin_tableau].strip()):
                # Dans les données, « | - | - | » peut être une ligne à remplir.
                if fin_tableau + 1 < len(lignes) and _separe_entete(
                    lignes[fin_tableau], lignes[fin_tableau + 1], dans_tableau=True
                ):
                    break
                fin_tableau += 1
            _flush_table(doc, [ligne.strip() for ligne in lignes[position:fin_tableau]], palette)
        elif line.startswith("|"):
            table_buffer.append(line)
        elif line.startswith("#### "):
            _poser_le_titre(doc, line[5:], 4)
        elif line.startswith("### "):
            _poser_le_titre(doc, line[4:], 3)
        elif line.startswith("## "):
            _poser_le_titre(doc, line[3:], 2)
        elif line.startswith("# "):
            if first_h1_done:
                _poser_le_titre(doc, line[2:], 1)
            else:
                # Premier # = titre principal du document (style hero), les
                # suivants redeviennent des Heading 1 ordinaires.
                para = _poser_le_titre(doc, line[2:], 0)
                _style_title(para, profile)
                first_h1_done = True
        elif _HR_PATTERN.match(line):
            continue  # séparateur horizontal : pas de texte littéral
        elif line.startswith("> "):
            para = doc.add_paragraph()
            _add_formatted_text(para, line[2:])
            for run in para.runs:
                run.italic = True
            if palette is not None:
                _encadre(para, palette)
        elif line.startswith("- ") or line.startswith("* "):
            para = doc.add_paragraph(style=_style_de_puce(doc, raw, lignes[:position]))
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
            if palette is not None and _ligne_courte(line):
                # 0.93 : des lignes courtes qui se suivent sans ligne vide
                # (une adresse, un en-tête) forment un bloc.
                suivante = lignes[position + 1].strip() if position + 1 < len(lignes) else ""
                if suivante and _ligne_courte(suivante):
                    para.paragraph_format.space_after = Pt(1)

    _flush_table(doc, table_buffer, palette)


def _style_de_puce(doc: DocumentObject, brute: str, avant: list[str]) -> str:
    """« Pose d'appareillage », puis « prises » en retrait : une sous-puce, pas une puce de plus."""
    retrait = len(brute.expandtabs(4)) - len(brute.expandtabs(4).lstrip())
    dessus = next((x.expandtabs(4) for x in reversed(avant) if re.match(r"\s*(?:[-*]|\d{1,9}\.)\s", x)
                   and len(x.expandtabs(4)) - len(x.expandtabs(4).lstrip()) < retrait), None) if retrait >= 2 else None
    return "List Bullet 2" if dessus is not None and "List Bullet 2" in doc.styles else "List Bullet"


def _ligne_courte(ligne: str) -> bool:
    return len(ligne) <= 80 and not _DEBUT_BLOC.match(ligne) and "|" not in ligne and not est_un_saut_de_page(ligne)


def _saut_de_page(doc: DocumentObject) -> None:
    para = doc.add_paragraph()
    para.paragraph_format.space_before = para.paragraph_format.space_after = Pt(0)
    para.paragraph_format.line_spacing = Pt(1)
    para.add_run().add_break(WD_BREAK.PAGE)


def _ombrage(proprietes: object, teinte: str) -> None:
    fond = OxmlElement("w:shd")
    fond.set(qn("w:val"), "clear")
    fond.set(qn("w:color"), "auto")
    fond.set(qn("w:fill"), teinte)
    proprietes.append(fond)  # type: ignore[attr-defined]


def _encadre(para: Paragraph, palette: Palette) -> None:
    """Une citation ou un « à retenir » : trait d'accent à gauche, fond léger."""
    para.paragraph_format.left_indent = Cm(0.4)
    proprietes = para._p.get_or_add_pPr()
    bords = OxmlElement("w:pBdr")
    gauche = OxmlElement("w:left")
    for cle, valeur in (("val", "single"), ("sz", "18"), ("space", "8"), ("color", palette.accent)):
        gauche.set(qn(f"w:{cle}"), valeur)
    bords.append(gauche)
    avant = proprietes.find(qn("w:spacing"))
    if avant is None:
        avant = proprietes.find(qn("w:ind"))
    if avant is not None:
        avant.addprevious(bords)
        fond = OxmlElement("w:shd")
        for cle, valeur in (("val", "clear"), ("color", "auto"), ("fill", palette.surface)):
            fond.set(qn(f"w:{cle}"), valeur)
        avant.addprevious(fond)
    else:
        proprietes.append(bords)


def _ligne_de_tableau(ligne: str) -> bool:
    return ligne.startswith("|") or (
        "|" in ligne and not _DEBUT_BLOC.match(ligne) and len(cellules_markdown(ligne)) > 1
    )


def _separe_entete(entete: str, ligne: str, *, dans_tableau: bool = False) -> bool:
    cellules = cellules_markdown(ligne)
    motif = r":?-{3,}:?" if dans_tableau else r":?-+:?"
    return len(cellules) == len(cellules_markdown(entete)) and all(
        re.fullmatch(motif, cellule) for cellule in cellules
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


_VALEUR_CHIFFREE = re.compile(r"^\s*(?:\*\*)?[+\-−–]?\s?\d[\d\s\u00a0\u202f.,]*\s*(?:€(?:\s*/\s*\w+\.?)?|%|[a-zA-Zµ²³°/]{0,8}\.?)?(?:\*\*)?\s*$")
_LIGNE_A_SIGNER = re.compile(r"^\W*(?:date et )?(?:signatures?|cachet|paraphe|bon pour accord|lu et approuvé)\b(?!\s*(?:le|du|électronique)\b)", re.IGNORECASE)
_LIGNE_DE_TOTAL = re.compile(r"^\s*(?:\*\*)?(?:(?:montant|prix)\s+)?(?:total|net à payer|reste à payer|solde à payer|à payer)\b", re.IGNORECASE)


def _bords_de_cellule(cellule: _Cell, teinte: str, *, cases: bool = False) -> None:
    """Des filets entre les lignes ; des cases entières (`cases`) quand on y écrit à la main, comme une feuille de présence."""
    bords = OxmlElement("w:tcBorders")
    for cote in ("top", "left", "bottom", "right"):
        bord = OxmlElement(f"w:{cote}")
        trace = cases or cote in ("top", "bottom")
        bord.set(qn("w:val"), "single" if trace else "nil")
        if trace:
            bord.set(qn("w:sz"), "4")
            bord.set(qn("w:color"), teinte)
        bords.append(bord)
    cellule._tc.get_or_add_tcPr().append(bords)


def _signes_insecables(lignes: list[list[str]]) -> list[int]:
    """Par colonne, le plus long de ce qui ne se coupe pas : un mot, ou un montant entier."""
    return [min(max([3, *(len(c) if _VALEUR_CHIFFREE.match(c) else max((len(m) for m in c.split()), default=0) for c in colonne)]), 26)
            for colonne in zip(*lignes, strict=True)]


def _largeurs_de_colonnes(lignes: list[list[str]], utile: int, taille: float, nombres: list[bool] | None = None, blanc: int = Cm(0.5)) -> list[int]:
    """Chaque colonne loge d'abord ce qui ne se coupe pas (un mot, un montant
    entier), puis le reste se partage selon la longueur des textes."""
    signe = taille * 0.56 * 12700
    minimums = [int(n * signe + blanc) for n in _signes_insecables(lignes)]
    envies = [int(min(max([len(ligne[j]) for ligne in lignes] + [3]), 60) * signe + blanc) for j in range(len(lignes[0]))]
    if sum(minimums) >= utile:
        return [utile * m // sum(minimums) for m in minimums]
    manques = [max(0, e - m) for e, m in zip(envies, minimums, strict=True)]
    reste = utile - sum(minimums)
    if sum(manques) <= reste:
        n = len(envies)
        remplies = [any(ligne[j].strip() for ligne in lignes[1:]) for j in range(n)]
        if n > 2 and remplies[0] and not all(remplies) and max(envies) <= utile // n:
            return [utile // n] * n  # Un planning, une feuille de présence : des colonnes égales, y compris celles qui attendent.
        # Tout tient sur une ligne : un peu d'air partout (une autre police est plus large), puis le surplus au texte le plus long.
        # Donné à « Prix unitaire HT », il laissait « Déménageur/s » coupé (0.94).
        air = min((utile - sum(envies)) // 2, sum(envies) // 8)
        largeurs = [e + air * e // sum(envies) for e in envies]
        textes = [j for j in range(n) if not (nombres and nombres[j])] or range(n)
        largeurs[max(textes, key=lambda j: envies[j])] += utile - sum(largeurs)
        return largeurs
    return [m + reste * manque // sum(manques) for m, manque in zip(minimums, manques, strict=True)]


#: « | Pour l'atelier | Pour la boutique | », sans rien dessous : la place de deux signatures, pas l'en-tête d'un tableau vide.
_SIGNATAIRE = re.compile(
    r"^\W*(?:pour\s|(?:date et )?signatures?\b|cachet\b|bon pour accord\b|lu et approuvé\b|(?:l[ea]\s+|l['’])[\w-]+(?:\s*[(:,].*)?$)", re.IGNORECASE)


def _place_des_signatures(lignes: list[list[str]]) -> bool:
    return 2 <= len(lignes[0]) <= 3 and all(_SIGNATAIRE.match(c.strip("*_ ")) for c in lignes[0]) and not any(c.strip() for ligne in lignes[1:] for c in ligne)


def _tableau_compose(doc: DocumentObject, lignes: list[list[str]], avec_entete: bool, palette: Palette) -> None:
    """0.93 : un tableau qu'on peut envoyer. Colonnes à la largeur de leur
    texte, chiffres à droite, en-tête à la couleur du document et répété à
    chaque page, totaux relevés, aucune ligne coupée entre deux pages."""
    ncols = max(len(c) for c in lignes)
    lignes = [rang_complet(c, ncols) for c in lignes]
    signatures = avec_entete and _place_des_signatures(lignes)
    if signatures:
        lignes, avec_entete = lignes[:1], False
    elif avec_entete and ncols > 1 and not any(c.strip() for c in lignes[0][1:]):
        # « | Client | | », « | | | » : une fiche à compléter, sans titres de colonnes. En bandeau plein, on n'y écrivait plus.
        lignes, avec_entete = lignes if lignes[0][0].strip() else lignes[1:] or lignes, False
    corps = lignes[1:] if avec_entete else lignes
    section = doc.sections[-1]
    utile = int(section.page_width or 0) - int(section.left_margin or 0) - int(section.right_margin or 0)
    propres = [[re.sub(r"\*\*|__|`", "", c) for c in ligne] for ligne in lignes]
    droite = [
        any(ligne[j].strip() for ligne in corps)
        and all(_VALEUR_CHIFFREE.match(ligne[j]) for ligne in corps if ligne[j].strip() not in ("", "-", "–", "—"))
        for j in range(ncols)
    ]
    taille, blanc, serree = float(doc.styles["Normal"].font.size.pt if doc.styles["Normal"].font.size else 11), Cm(0.5), False
    besoin = sum(_signes_insecables(propres)) * 0.64 * 12700
    if ncols > 6 and besoin * taille + ncols * blanc > utile:
        # Douze mois et leur total : « Septembre » ni « 17 700 € » ne se coupent, le tableau se resserre, sans passer sous six points (0.94).
        blanc, serree = Cm(0.2), True
        taille = max(6.0, min(taille, int((utile - ncols * blanc) / besoin * 2) / 2))
    largeurs = _largeurs_de_colonnes(propres, utile, taille * 64 / 56 if serree else taille, droite, blanc)
    if signatures:
        largeurs = [utile // ncols] * ncols  # Chacun signe dans une case aussi large que l'autre.
    libres = [c for ligne in corps for c in ligne[1:] if ncols > 2 or not ligne[0].strip()]
    cases = not signatures and len(libres) > 1 and sum(not c.strip() for c in libres) * 2 >= len(libres)
    entete_clair = contraste("FFFFFF", palette.accent) >= 4.5
    fond_entete = palette.accent if entete_clair or contraste("111111", palette.accent) >= 7 else palette.accent_texte
    encre_entete = "FFFFFF" if contraste("FFFFFF", fond_entete) >= 4.5 else "111111"

    table = doc.add_table(rows=0, cols=ncols)
    table.style = "Table Grid"
    table.autofit = False
    for j, largeur in enumerate(largeurs):
        table.columns[j].width = Emu(largeur)
    if serree:
        marges = OxmlElement("w:tblCellMar")
        for cote in ("left", "right"):
            marge = OxmlElement(f"w:{cote}")
            marge.set(qn("w:w"), "45")
            marge.set(qn("w:type"), "dxa")
            marges.append(marge)
        # L'ordre du schéma Word : les marges des cases juste avant « tblLook ».
        apparence = table._tbl.tblPr.find(qn("w:tblLook"))
        table._tbl.tblPr.append(marges) if apparence is None else apparence.addprevious(marges)
    for i, cellules in enumerate(lignes):
        rangee = table.add_row()
        proprietes = rangee._tr.get_or_add_trPr()
        proprietes.append(OxmlElement("w:cantSplit"))
        entete = avec_entete and i == 0
        total = not entete and any(_LIGNE_DE_TOTAL.match(c) for c in cellules)
        a_signer = signatures or (not entete and any(_LIGNE_A_SIGNER.match(c) for c in cellules))
        if a_signer:
            # 0.93 (Plateau, passe 4) : on signe à la main, dans une ligne haute.
            rangee.height, rangee.height_rule = Cm(2), WD_ROW_HEIGHT_RULE.AT_LEAST
        elif not entete and not any(c.strip() for c in cellules[1:] or cellules):
            # Une ligne vide se remplit au stylo ; seule dans son tableau, c'est un cadre pour écrire.
            seule = len(corps) == 1 and not cellules[0].strip()
            rangee.height, rangee.height_rule = Cm(2) if seule else Cm(0.85), WD_ROW_HEIGHT_RULE.AT_LEAST
        if entete:
            proprietes.append(OxmlElement("w:tblHeader"))
        for j, texte in enumerate(cellules):
            cellule = rangee.cells[j]
            cellule.width = Emu(largeurs[j])
            # L'ordre du schéma Word : bordures, fond, alignement vertical.
            _bords_de_cellule(cellule, palette.filet, cases=cases)
            if entete or total:
                _ombrage(cellule._tc.get_or_add_tcPr(), fond_entete if entete else melange(palette.surface, palette.accent, 0.06))
            cellule.vertical_alignment = WD_ALIGN_VERTICAL.TOP if a_signer else WD_ALIGN_VERTICAL.CENTER
            paragraphe = cellule.paragraphs[0]
            paragraphe.paragraph_format.space_before = paragraphe.paragraph_format.space_after = Pt(3)
            paragraphe.paragraph_format.line_spacing = 1.0
            # Les lignes d'un même tableau court restent ensemble.
            paragraphe.paragraph_format.keep_with_next = len(lignes) <= 14 and i < len(lignes) - 1
            _add_formatted_text(paragraphe, texte)
            if droite[j]:
                paragraphe.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            for run in paragraphe.runs:
                if serree:
                    run.font.size = Pt(taille)
                if entete or total:
                    run.bold = True
                if entete:
                    run.font.color.rgb = _color(encre_entete)
    suite = doc.add_paragraph()
    suite.paragraph_format.space_after = Pt(4)
    suite.paragraph_format.line_spacing = Pt(6)


def _flush_table(doc: DocumentObject, buffer: list[str], palette: Palette | None = None) -> None:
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
    lignes = [cellules_markdown(r) for i, r in enumerate(rows) if not (i == 1 and avec_entete) and not re.fullmatch(r"\|?(?:\s*:?-{3,}:?\s*\|?)+", r)]
    if not lignes:
        return
    if not avec_entete and (len(lignes) < 2 or any(len(c) < 2 for c in lignes)):
        for cellules in lignes:
            para = doc.add_paragraph()
            _add_formatted_text(para, "\t".join(cellules))
        return

    if palette is not None:
        _tableau_compose(doc, lignes, avec_entete, palette)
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
    # Une case qui ne porte qu'un montant n'a rien à couper.
    text = montants_insecables(text) if len(text) > 24 else text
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
        elif part.startswith("~~"):
            run = para.add_run(part[2:-2])
            run.font.strike = True  # « ~~45 €~~ 35 € » : l'ancien prix, barré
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
