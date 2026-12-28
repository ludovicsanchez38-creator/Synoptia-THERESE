"""P-104 : documents PDF du chat avec le moteur et le thème des factures."""

import asyncio
import re
import unicodedata
from io import BytesIO
from typing import Any

from app.services.invoice_pdf import _draw_footer, _texte_pdf
from app.services.pdf_theme import SYNOPTIA_THEME
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Flowable,
    HRFlowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from .base import BaseSkill, FileFormat, SkillParams, SkillResult
from .lettre_docx import est_une_lettre, lire_la_lettre
from .markdown_docx import _LIGNE_DE_TOTAL, _VALEUR_CHIFFREE, _place_des_signatures
from .markdown_table import cellules_markdown, page_a_coucher, rang_complet
from .marques_document import (
    SEPARATEUR,
    est_un_saut_de_page,
    meme_titre,
    montants_insecables,
    positions_des_sauts,
    rendre_les_lignes_a_remplir,
)


def _texte(texte: str, *, corps: bool = True) -> str:
    """Emphases équilibrées ; tout passage ambigu reste du texte échappé."""
    # Seules des paires simples, sans attribut ni autre balise. Les exemples
    # de code et le HTML mêlé restent littéraux. Tout passe encore par l'échappement.
    if corps and "<" in texte and not re.search(r"[`*]", texte):
        simple = re.sub(r"<(b|strong|i|em)>([^<>\n]+)</\1>",
                        lambda m: f"**{m[2]}**" if m[1] in ("b", "strong") else f"*{m[2]}*", texte)
        if "<" not in simple and ">" not in simple:
            texte = simple
    texte = _texte_pdf(unicodedata.normalize("NFC", texte))
    # Le code déjà échappé reste littéral, même dans une emphase. Les entités
    # protègent ses astérisques de la pile et ses espaces du repli de Paragraph.
    texte = re.sub(
        r"(?<!`)`([^`]+)`(?!`)",
        lambda code: '<font name="Courier">'
        + code[1].replace("*", "&#42;").replace(" ", "&#160;")
        + "</font>",
        texte,
    )
    # L'ancien prix, barré ; jamais à cheval sur une autre emphase.
    texte = re.sub(r"~~(?=\S)([^~*<>\n]+?)(?<=\S)~~", r"<strike>\1</strike>", texte)
    balises = {1: "i", 2: "b"}
    ouvertures = {1: [1], 2: [2], 3: [2, 1]}
    pile: list[int] = []
    resultat: list[str] = []
    position = 0
    for marqueur in re.finditer(r"\*+", texte):
        taille = len(marqueur[0])
        avant = texte[position:marqueur.start()]
        apres = texte[marqueur.end():marqueur.end() + 1]
        if taille == 1 and (avant[-1:].isdigit() and apres.isdigit() or not avant[-1:].strip() and not apres.strip()):
            # « 3*4 m », « 3 * 4 m » : une multiplication ; le gras du reste de la phrase n'en dépend pas (0.94).
            resultat.append(avant + "*")
            position = marqueur.end()
            continue
        if taille not in ouvertures or avant.endswith("\\"):
            return texte
        resultat.append(avant)
        fermeture = 0
        nombre = 0
        for ouverture in reversed(pile):
            fermeture += ouverture
            nombre += 1
            if fermeture >= taille:
                break
        if fermeture == taille and avant and not avant[-1].isspace():
            for _ in range(nombre):
                resultat.append(f"</{balises[pile.pop()]}>")
        elif (
            apres and not apres.isspace()
            and not any(o in pile for o in ouvertures[taille])
        ):
            for ouverture in ouvertures[taille]:
                pile.append(ouverture)
                resultat.append(f"<{balises[ouverture]}>")
        else:
            return texte
        position = marqueur.end()
    if pile:
        return texte
    resultat.append(texte[position:])
    return "".join(resultat)


def _est_une_separation(ligne: str, tirets: int = 1) -> bool:
    """« |---|:---:| », quel que soit le nombre de colonnes que le modèle y a mis. « | - | - | » dans un tableau est une ligne de cases vides."""
    return "|" in ligne and all(re.fullmatch(rf":?-{{{tirets},}}:?", c) for c in cellules_markdown(ligne))


def _cases(rangs: list[list[str]], noms: list[str], styles: Any, a_droite: list[bool], echelle: float) -> list[list[Paragraph]]:
    """Les cases d'un tableau : le style de leur rang, les nombres à droite, un montant qui ne se coupe pas dans une colonne étroite."""
    prets: dict[tuple[str, bool], ParagraphStyle] = {}
    for nom in set(noms):
        for droite in (False, True):
            base = styles[nom]
            prets[nom, droite] = ParagraphStyle(
                f"{nom}_{droite}", parent=base, fontSize=base.fontSize * echelle, leading=base.leading * echelle, alignment=TA_RIGHT if droite else base.alignment)
    etroites = len(a_droite) > 6
    return [[Paragraph(_texte(montants_insecables(c) if etroites else c), prets[nom, a_droite[j]]) for j, c in enumerate(cellules)]
            for nom, cellules in zip(noms, rangs, strict=True)]


def _largeurs(rangs: list[list[Paragraph]], largeur: float, blanc: float = 13) -> list[float]:
    """Des colonnes égales, sauf si l'une coupe un mot : « FACT-2026-00 / 1 » (0.93).

    Chaque colonne reçoit alors de quoi écrire son mot le plus long, et le reste
    se partage selon la longueur des textes."""
    colonnes = list(zip(*rangs, strict=True))
    egale = largeur / len(colonnes)
    mots = [max((c.minWidth() for c in colonne), default=0) + blanc for colonne in colonnes]
    if max(mots) <= egale or sum(mots) > largeur:
        return [egale] * len(colonnes)
    # Un Paragraph sait mesurer sa ligne la plus longue quand rien ne la coupe.
    textes = []
    for colonne in colonnes:
        for cellule in colonne:
            cellule.wrap(10_000, 10_000)
        textes.append(max(float(c.getActualLineWidths0()[0]) if c.getActualLineWidths0() else 0.0 for c in colonne))
    reste, poids = largeur - sum(mots), sum(max(t - m, 1) for t, m in zip(textes, mots, strict=True))
    return [mot + reste * max(texte - mot, 1) / poids for mot, texte in zip(mots, textes, strict=True)]


def _lettre(contenu: str, corps: ParagraphStyle, liste: ParagraphStyle, serre: float) -> list[Flowable]:
    """Expéditeur à gauche, destinataire et date à droite, objet en gras, signature à droite."""
    lettre = lire_la_lettre(contenu)
    serres = ParagraphStyle("LettreBloc", parent=corps, spaceAfter=0)
    a_droite = ParagraphStyle("LettreDroite", parent=serres, leftIndent=90 * mm)
    elements: list[Flowable] = [Paragraph(_texte(x), serres) for x in lettre.expediteur]
    for bloc in (lettre.destinataire, lettre.dates):
        if bloc:
            elements += [Spacer(1, 14 * serre), *(Paragraph(_texte(x), a_droite) for x in bloc)]
    elements.append(Spacer(1, 18 * serre))
    elements += [Paragraph(_texte(x if "**" in x else re.sub(r"^([^:]+:)", r"**\1**", x)), serres) for x in lettre.objets]
    elements.append(Spacer(1, 14 * serre))
    for x in lettre.corps[: lettre.politesse + 1]:
        puce = re.match(r"^[-*]\s+(.*)$", x)
        elements.append(Paragraph(_texte(puce[1]), liste, bulletText="•") if puce else Paragraph(_texte(x), corps))
    if signature := lettre.corps[lettre.politesse + 1:]:
        # La place d'une signature à la main, jamais seule à la page suivante.
        elements.append(KeepTogether([Spacer(1, 40 * serre), *(Paragraph(_texte(x), a_droite) for x in signature)]))
    return elements


class PdfSkill(BaseSkill):
    """Le contenu reste du texte : aucun code ni ressource externe exécutés."""

    skill_id = "pdf-pro"
    name = "Document PDF"
    description = "Génère un PDF structuré et paginé avec le style Synoptia"
    output_format = FileFormat.PDF

    def get_system_prompt_addition(self) -> str:
        return (
            "Rédige le contenu du PDF en texte ou Markdown : titres (#, ##, ###), "
            "paragraphes, listes (- ou 1.), gras, italique et tableaux simples "
            "avec une ligne d'en-tête et une ligne de séparation. "
            "Ne fournis ni code Python ni HTML."
        )

    async def execute(self, params: SkillParams) -> SkillResult:
        if not params.content.strip():
            raise ValueError("Le contenu du PDF est vide.")
        file_id = self.generate_file_id()
        output_path = self.get_output_path(file_id, params.title).resolve()
        if not output_path.is_relative_to(self.output_dir.resolve()):
            raise ValueError("Chemin du PDF hors du dossier de sortie autorisé.")

        # Comme les autres documents, la génération ne bloque pas le chat.
        # Le rendu en mémoire évite de laisser un fichier incomplet en cas d'erreur.
        avis = None
        if params.metadata.get("_une_page"):
            contenu, avis = await asyncio.to_thread(self._sur_une_page, params)
        else:
            contenu = await asyncio.to_thread(self._construire, params)
        with output_path.open("xb") as fichier:
            fichier.write(contenu)
        return SkillResult(
            file_id=file_id,
            file_path=output_path,
            file_name=output_path.name,
            file_size=len(contenu),
            mime_type=self.get_mime_type(),
            format=self.output_format,
            avertissement=avis,
        )

    def _sur_une_page(self, params: SkillParams) -> tuple[bytes, str | None]:
        """« Un PDF d'une page » : le texte se resserre par paliers, sans devenir illisible."""
        from app.services.skills.une_page import TROP_LONG
        from pypdf import PdfReader

        for serre in (1.0, 0.92, 0.85, 0.8):
            rendu = self._construire(params, serre)
            if (pages := len(PdfReader(BytesIO(rendu)).pages)) == 1:
                return rendu, None
        return rendu, TROP_LONG.format(pages=pages)

    def _construire(self, params: SkillParams, serre: float = 1.0) -> bytes:
        theme = SYNOPTIA_THEME
        styles = theme.get_styles()
        corps = ParagraphStyle(
            "DocumentCorps", parent=styles["normal"], fontSize=10, leading=14,
            spaceAfter=7, splitLongWords=1,
        )
        liste = ParagraphStyle(
            "DocumentListe", parent=corps, leftIndent=14, firstLineIndent=0,
            bulletFontName=theme.font_regular, bulletFontSize=10, spaceAfter=4,
        )
        citation = ParagraphStyle("DocumentCitation", parent=corps, leftIndent=14)
        code = ParagraphStyle(
            "DocumentCode", parent=corps, fontName="Courier", fontSize=9,
            leading=12, spaceAfter=0,
        )
        titres = {
            niveau: ParagraphStyle(
                f"DocumentTitre{niveau}", parent=styles["heading"],
                fontSize=taille, leading=taille + 4, keepWithNext=True,
            )
            for niveau, taille in ((1, 16), (2, 13), (3, 11))
        }
        titre_du_document = ParagraphStyle("DocumentTitre", parent=styles["title"])
        for style in (corps, liste, citation, code, *titres.values(), titre_du_document) if serre < 1 else ():
            style.fontSize, style.leading = style.fontSize * serre, style.leading * serre
            style.spaceBefore, style.spaceAfter = style.spaceBefore * serre**3, style.spaceAfter * serre**3
        tampon = BytesIO()
        contenu = unicodedata.normalize("NFC", rendre_les_lignes_a_remplir(params.content)).strip()
        couchee = page_a_coucher(contenu)
        document = SimpleDocTemplate(
            tampon, pagesize=landscape(A4) if couchee else A4, title=params.title, author="THÉRÈSE",
            leftMargin=theme.margin_left * mm, rightMargin=theme.margin_right * mm,
            topMargin=20 * serre**2 * mm, bottomMargin=28 * serre * mm,
        )

        def pied_de_page(canvas: Any, doc: Any) -> None:
            canvas.saveState()
            if couchee:  # Le pied est dessiné pour une page en hauteur : il se centre.
                canvas.translate((document.pagesize[0] - A4[0]) / 2, 0)
            _draw_footer(canvas, doc, theme, ["Rédigé avec l’IA de THÉRÈSE"])
            canvas.restoreState()

        if est_une_lettre(contenu):
            # 0.94 : la même lettre que dans un Word. « Courrier Durance Habitat », le nom du fichier, s'imprimait en grand au-dessus.
            document.build(_lettre(contenu, corps, liste, serre), onFirstPage=pied_de_page, onLaterPages=pied_de_page)
            return tampon.getvalue()
        lignes = contenu.splitlines()
        # Le premier titre du contenu est souvent celui du document, à un nom près : il s'imprimait deux fois, l'un sous l'autre (passe 10).
        sien = re.match(r"^\s*#\s+(.+?)\s*$", lignes[0]) if lignes else None
        repete = sien is not None and meme_titre(sien[1], params.title)
        elements: list[Flowable] = [Paragraph(_texte(sien[1] if sien and repete else params.title, corps=False), titre_du_document)]
        sauts = positions_des_sauts(lignes)
        paragraphe: list[str] = []
        sous_liste = ParagraphStyle("DocumentSousListe", parent=liste, leftIndent=28, bulletIndent=14)
        sous_une_puce = False

        def terminer_paragraphe() -> None:
            if paragraphe:
                elements.append(Paragraph(_texte("\n".join(paragraphe)).replace("\n", "<br/>"), corps))
                paragraphe.clear()

        i = 0
        while i < len(lignes):
            ligne = lignes[i].strip()
            titre = re.match(r"^(#{1,6})\s+(.+)$", ligne)
            puce = re.match(r"^(?:([-*+])|([0-9]+)[.)])\s+(.+)$", ligne)
            if not ligne:
                terminer_paragraphe()
            elif est_un_saut_de_page(ligne):
                terminer_paragraphe()
                if i in sauts:
                    elements.append(PageBreak())
            elif ligne.startswith("```"):
                terminer_paragraphe()
                i += 1
                # Le code est du texte brut, même avec une clôture manquante.
                while i < len(lignes) and not lignes[i].strip().startswith("```"):
                    elements.append(
                        Preformatted(
                            lignes[i].expandtabs(4), code,
                            maxLineLength=int((document.width - 12) / (code.fontSize * 0.6)),
                        ) if lignes[i].strip() else Spacer(1, code.leading)
                    )
                    i += 1
                elements.append(Spacer(1, 7))
            elif re.fullmatch(SEPARATEUR, ligne):
                terminer_paragraphe()
                elements.append(HRFlowable(
                    width="100%", color=theme.c_border, thickness=0.5,
                    spaceBefore=7, spaceAfter=7,
                ))
            elif ligne.startswith("> "):
                terminer_paragraphe()
                elements.append(Paragraph(f"<i>{_texte(ligne[2:])}</i>", citation))
            elif titre:
                terminer_paragraphe()
                # Le registre reprend souvent le premier titre du contenu.
                if not (i == 0 and (repete or titre[2] == unicodedata.normalize("NFC", params.title))):
                    elements.append(Paragraph(_texte(titre[2]), titres[min(len(titre[1]), 3)]))
            elif puce:
                terminer_paragraphe()
                retrait = len(lignes[i].expandtabs(4)) - len(lignes[i].expandtabs(4).lstrip())
                elements.append(Paragraph(
                    _texte(puce[3]), sous_liste if retrait >= 2 and sous_une_puce else liste, bulletText=f"{puce[2]}." if puce[2] else "•",
                ))
                sous_une_puce = True
            elif (
                "|" in ligne and i + 1 < len(lignes)
                and 1 <= len(entete := cellules_markdown(ligne)) <= 40
                and _est_une_separation(lignes[i + 1])
            ):
                terminer_paragraphe()
                rangs = [entete]
                i += 2
                while i < len(lignes) and "|" in lignes[i]:
                    cellules = cellules_markdown(lignes[i])
                    if len(cellules) != len(entete) and not lignes[i].strip().startswith("|"):
                        break
                    if not _est_une_separation(lignes[i], 3):  # Un trait posé avant le total, ou un second tableau collé au premier.
                        rangs.append(cellules)
                    i += 1
                # 0.94 : « | Total TTC | 1 543,20 € | », deux cases sous quatre titres, coupait le tableau et s'imprimait avec ses barres.
                colonnes = max(len(r) for r in rangs)
                rangs = [rang_complet(r, colonnes) for r in rangs]
                entete = rangs[0]
                # 0.94 : une fiche à compléter n'a pas de titres de colonnes ; on signe et on écrit à la main dans des lignes hautes.
                signatures = _place_des_signatures(rangs)
                sans_entete = len(entete) > 1 and len(rangs) > 1 and not any(c.strip() for c in entete[1:])
                if sans_entete and not entete[0].strip():
                    rangs = rangs[1:]
                # Les montants à droite et le total en gras, comme dans un Word.
                corps_du_tableau = rangs if sans_entete else rangs[1:]
                a_droite = [any(r[j].strip() for r in corps_du_tableau) and all(
                    _VALEUR_CHIFFREE.match(r[j]) for r in corps_du_tableau if r[j].strip() not in ("", "-", "–", "—")) for j in range(len(entete))]

                noms = ["cell_header" if rang == 0 and not sans_entete else "cell_bold" if any(_LIGNE_DE_TOTAL.match(c) for c in cellules) else "cell"
                        for rang, cellules in enumerate(rangs)]
                donnees = _cases(rangs, noms, styles, a_droite, 1.0)
                besoin = sum(max(c.minWidth() for c in colonne) for colonne in zip(*donnees, strict=True))
                marge = 6
                if len(entete) > 6 and besoin + 13 * len(entete) > document.width:
                    # « Septembre » ni « 17 700 € » ne se coupent : le tableau se resserre, sans passer sous cinq points.
                    marge = 2
                    donnees = _cases(rangs, noms, styles, a_droite, max(0.6, min(1.0, (document.width - 5 * len(entete)) / besoin)))
                hauteurs = [
                    57 if rang and signatures else 25 if (rang or sans_entete) and not any(c.strip() for c in cellules[1:] or cellules) else None
                    for rang, cellules in enumerate(rangs)]
                largeur_cellule = document.width / len(entete) - 2 * marge
                if any(
                    cellule.wrap(largeur_cellule, document.height)[1] > document.height / 2
                    for rang in donnees for cellule in rang
                ):
                    # Une cellule géante (notamment l'en-tête répété) peut empêcher
                    # Table de se scinder. Les paragraphes gardent chaque cellule
                    # dans l'ordre et coupent les mots longs sur autant de pages
                    # que nécessaire, sans répétition ni suppression de texte.
                    elements.extend(
                        Paragraph(cellule.text, corps) for rang in donnees for cellule in rang
                    )
                    continue
                tableau = Table(
                    donnees, colWidths=_largeurs(donnees, document.width, 2 * marge + 1),
                    rowHeights=hauteurs if any(hauteurs) else None,
                    repeatRows=0 if sans_entete else 1, splitByRow=1, splitInRow=0 if any(hauteurs) else 1, spaceAfter=8,
                )
                tableau.setStyle(TableStyle([
                    *([] if sans_entete else [("BACKGROUND", (0, 0), (-1, 0), theme.c_primary_dark)]),
                    ("ROWBACKGROUNDS", (0, 0 if sans_entete else 1), (-1, -1), [theme.c_bg_light, theme.c_bg_stripe]),
                    ("GRID", (0, 0), (-1, -1), 0.4, theme.c_border),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ("LEFTPADDING", (0, 0), (-1, -1), marge),
                    ("RIGHTPADDING", (0, 0), (-1, -1), marge),
                ]))
                elements.append(tableau)
                continue
            else:
                paragraphe.append(ligne)
            i += 1
        terminer_paragraphe()
        document.build(elements, onFirstPage=pied_de_page, onLaterPages=pied_de_page)
        return tampon.getvalue()
