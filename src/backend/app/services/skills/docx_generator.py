"""
THERESE v2 - Word Document Generator Skill

Génère des documents Word (.docx) avec le style Synoptia.
Approche code-execution avec fallback parser legacy.
"""

import copy
import logging
import math
import re
from pathlib import Path
from typing import Any

from app.services.demande_comprise import AFFICHE
from app.services.export_profile import ExportProfile
from app.services.skills.base import FileFormat, SkillParams, SkillResult
from app.services.skills.code_executor import (
    MIN_CONTENT_ELEMENTS,
    CodeGenSkill,
    contenu_ressemble_a_du_python,
    retirer_code_python,
)
from app.services.skills.guides_de_format import GUIDE_WORD
from app.services.skills.lettre_docx import est_une_lettre, rendre_la_lettre
from app.services.skills.logo_office import logo_word
from app.services.skills.markdown_docx import ajouter_markdown, texte_de_titre
from app.services.skills.markdown_table import page_a_coucher
from app.services.skills.marques_document import (
    SEPARATEUR,
    meme_titre,
    montants_insecables,
    rendre_les_lignes_a_remplir,
)
from app.services.skills.prompts_de_code import PROMPTS
from app.services.skills.une_page import (
    agrandir_affiche,
    mettre_en_paysage,
    remplir_la_page,
    tenir_sur_une_page,
)
from app.services.style_document import (
    Palette,
    charte_enregistree,
    colorer_les_passages,
    fond_de_page,
    lisible_sur,
    palette_des_pages,
)
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt, RGBColor

logger = logging.getLogger(__name__)


# Palette Synoptia
SYNOPTIA_COLORS = {
    "background": RGBColor(0x0B, 0x12, 0x26),
    "text": RGBColor(0xE6, 0xED, 0xF7),
    "muted": RGBColor(0xA9, 0xB8, 0xD8),
    "primary": RGBColor(0x17, 0x33, 0xA6),
    "accent_cyan": RGBColor(0x22, 0xD3, 0xEE),
    "accent_magenta": RGBColor(0xE1, 0x1D, 0x8D),
    # Couleurs claires pour documents imprimables
    "heading": RGBColor(0x0F, 0x1E, 0x6D),
    "body": RGBColor(0x1A, 0x1A, 0x2E),
}


#: « Voici le document : », « Je te prépare le contrat », « Quel est le montant ? », seuls : le modèle parle, le document manque.
_PHRASE_D_ANNONCE = re.compile(
    r"\A\W*(?:voici|voil[àa]|je\b|j['’]ai\b|bien s[ûu]r|d['’]accord|parfait|merci|d[ée]sol[ée])|[:?]\W*\Z", re.IGNORECASE)
_GRAS_LITTERAL_RE = re.compile(r"\*\*(.+?)\*\*|__(.+?)__")
_SEPARATEUR_LITTERAL_RE = re.compile(rf"^\s*{SEPARATEUR}\s*$")


def _gras_litteral_repare(paragraphe: Any) -> bool:
    """« Le prix est **1 500 €** » -> « 1 500 € » en gras, mise en forme du
    premier run gardée. Un paragraphe avec lien est laissé tel quel."""
    texte = paragraphe.text
    if not _GRAS_LITTERAL_RE.search(texte) or paragraphe._element.xpath("./w:hyperlink"):
        return False
    premier = paragraphe.runs[0]._element.rPr if paragraphe.runs else None
    modele = copy.deepcopy(premier) if premier is not None else None
    for run in list(paragraphe.runs):
        run._element.getparent().remove(run._element)
    morceaux: list[tuple[str, bool]] = []
    debut = 0
    for trouve in _GRAS_LITTERAL_RE.finditer(texte):
        if trouve.start() > debut:
            morceaux.append((texte[debut:trouve.start()], False))
        morceaux.append((trouve.group(1) or trouve.group(2), True))
        debut = trouve.end()
    if debut < len(texte):
        morceaux.append((texte[debut:], False))
    for morceau, gras in morceaux:
        run = paragraphe.add_run(morceau)
        if modele is not None:
            run._element.insert(0, copy.deepcopy(modele))
        if gras:
            run.bold = True
    return True


def _corps_a_lire_de_loin(contenu: str) -> float:
    """« Gros caractères » : la taille du texte selon ce qu'il y a à dire,
    pour qu'une fiche courte garde sa page et la remplisse."""
    lignes = [ligne for ligne in contenu.split("\n") if ligne.strip()]
    poids = sum(max(1, math.ceil(len(ligne) / 45)) for ligne in lignes)
    return next((taille for plafond, taille in ((12, 26.0), (15, 24.0), (19, 22.0), (24, 19.0), (32, 16.0)) if poids <= plafond), 14.0)


class DocxSkill(CodeGenSkill):
    """
    Skill de génération de documents Word.

    Crée des documents .docx professionnels avec le style Synoptia.
    Approche code-execution : le LLM génère du code python-docx.
    Fallback automatique vers l'ancien parser Markdown.
    """

    skill_id = "docx-pro"
    name = "Document Word Professionnel"
    description = "Génère un document Word structuré avec le style Synoptia"
    output_format = FileFormat.DOCX

    def __init__(self, output_dir: Path):
        super().__init__(output_dir)

    def get_system_prompt_addition(self) -> str:
        """Consigne de la voie code (0.93) : la même que dans une conversation.
        Les couleurs viennent de la demande, plus de ce texte."""
        consigne: str = PROMPTS["docx"]
        return consigne

    def get_markdown_prompt_addition(self) -> str:
        """Instructions Markdown pour modèles non code-capable."""
        return """
## Instructions pour génération de document Word

Génère le contenu du document en Markdown bien structuré.
Utilise :
- # Titre principal (un seul, en début de document)
- ## Sections principales
- ### Sous-sections
- Listes à puces (- item) et listes numérotées (1. item)
- **gras** pour les termes importants
- *italique* pour les nuances
- Tableaux Markdown (| col1 | col2 |) pour les données tabulaires

### Structure attendue
1. Introduction (contexte, objectif)
2. Corps (sections logiques avec titres)
3. Conclusion (résumé, prochaines étapes)

NE génère PAS de code Python. Écris directement le contenu textuel du document.
""" + GUIDE_WORD

    async def _fallback_execute(
        self, params: SkillParams, file_id: str, output_path: Path
    ) -> SkillResult:
        """
        Fallback : ancien parser Markdown -> python-docx.

        Args:
            params: Paramètres de génération
            file_id: ID du fichier pré-généré
            output_path: Chemin de sortie pré-calculé

        Returns:
            Résultat avec chemin vers le fichier généré
        """
        doc, avis = self.composer(params)
        logo_word(doc)
        doc.save(str(output_path))

        # Calculer la taille
        file_size = output_path.stat().st_size

        logger.info(f"Generated DOCX (fallback): {output_path} ({file_size} bytes)")

        return SkillResult(
            file_id=file_id,
            file_path=output_path,
            file_name=output_path.name,
            file_size=file_size,
            mime_type=self.get_mime_type(),
            format=self.output_format,
            avertissement=avis,
        )

    def composer(self, params: SkillParams) -> tuple[Any, str | None]:
        """Même mise en page pour la mesure avant accord et pour le fichier écrit."""
        # Créer le document, au format A4 et aux couleurs demandées
        style = params.metadata.get("_style_demande")
        affiche = bool(params.metadata.get("_affiche"))
        if affiche:
            # 0.93 (Plateau, passe 7) : « Une affiche pour la vitrine » sortait en corps 11, en haut d'une page vide.
            style = {"grand": True, "centre": "tout", **(style or {})}
            if not style.get("police") and not charte_enregistree():
                # Arial et sa substitution libre ont les mêmes largeurs que
                # les métriques disponibles pour le calcul des retours à la ligne.
                style["police"] = "Arial"
        palette = palette_des_pages(style)
        doc = Document()
        self._setup_styles(doc, palette, corps=_corps_a_lire_de_loin(params.content) if (style or {}).get("grand") else None)

        if (style or {}).get("paysage") or (not affiche and page_a_coucher(params.content)):
            mettre_en_paysage(doc)
        if fond := fond_de_page(style):
            self._poser_le_fond(doc, fond)

        # 0.91 : un Markdown qui commence par « # Titre » porte son propre
        # titre. Le poser en plus du titre demandé l'affichait deux fois
        # (Title puis Heading 1, proposition de Karim du 06/12).
        contenu = rendre_les_lignes_a_remplir(retirer_code_python(params.content))
        if affiche:
            contenu = re.sub(r"(?<=\d) (?=[hH]\b)", "\u00a0", contenu)  # « à 10 », puis « h » seul sur sa ligne, en très grand.
            contenu = re.sub(r"(?<=\d\u00a0[hH]) (?=\d{2}\b)", "\u00a0", contenu)
            if not re.search(r"(?m)^\s*#{1,3}\s+\S", contenu):
                # Sans titre écrit, sa première ligne l'est : le nom du fichier s'imprimait au-dessus.
                contenu = re.sub(r"\A\s*(?:\*\*)?(.+?)(?:\*\*)?[ \t]*(?=\n|\Z)", r"# \1", contenu, count=1)
        signatures: list[Any] = []
        if est_une_lettre(contenu):
            rendre_la_lettre(doc, contenu, accent=palette.accent_texte if palette.origine == "demande" else None)
        else:
            premier = re.search(r"(?m)^\s*(#{2,3})\s+(.+?)\s*$", contenu)
            if premier and not re.search(r"(?m)^\s*#\s", contenu[:premier.end()]) and params.title and meme_titre(texte_de_titre(premier[2]), params.title):
                # « ## CONVENTION DE DÉPÔT-VENTE », sous l'adresse recopiée : c'est le titre du document, écrit un cran trop bas.
                contenu = contenu[:premier.start(1)] + "#" + contenu[premier.end(1):]
            titre_du_contenu = self._titre_en_tete(contenu) or self._titre_sous_une_adresse(contenu, params.title)
            if titre_du_contenu is None and affiche and re.search(r"(?m)^\s*#{1,3}\s+\S", contenu):
                # « DOMAINE SAUVAIRE », puis « # FERMÉ POUR LES FÊTES » : l'affiche dit déjà tout, le nom du fichier s'y imprimait en plus grand.
                titre_du_contenu = params.title
            if titre_du_contenu is None:
                doc.add_heading(montants_insecables(params.title), level=0)
                premiere = next((x for x in contenu.splitlines() if x.strip()), "")
                if len(premiere) <= 90 and meme_titre(premiere, params.title) and meme_titre(params.title, premiere) and len(premiere.split()) == len(params.title.split()):
                    contenu = contenu.replace(premiere, "", 1)  # « CONVENTION DE PRÊT », en simple ligne sous « Convention de prêt » (passe 10).
            self._add_content(
                doc, contenu, titre_deja_pose=titre_du_contenu is None, palette=palette
            )
            signatures = self._resserrer(doc)
            self._titre_sur_une_ligne(doc)

        agrandir = affiche and style and (style.get("agrandir_affiche") or any(m.get("grand") for m in style.get("mots", [])))
        if (style or {}).get("mots") and not agrandir:
            self._colorer_les_passages(doc, style, palette)
        if centre := (style or {}).get("centre"):
            self._centrer(doc, centre)
        if affiche:
            self._au_milieu_de_la_page(doc)
            # La version suivante (« la date en rouge ») reste une affiche, sans que personne ait à le redire.
            doc.core_properties.category = AFFICHE

        # Ajouter le footer Synoptia
        self._add_footer(doc, palette)

        avis = tenir_sur_une_page(doc, signatures=signatures) if affiche or params.metadata.get("_une_page") else None
        if affiche and avis is None and (style or {}).get("grand"):
            remplir_la_page(doc)

        if agrandir and style:
            # La couleur découpe les passages après la mise en page initiale.
            sans_taille = {**style, "mots": [dict(m, grand=False) for m in style.get("mots", [])]}
            self._colorer_les_passages(doc, sans_taille, palette)
            if avis is None:
                agrandir_affiche(doc, style)
        return doc, avis

    @staticmethod
    def _colorer_les_passages(doc: Any, style: dict[str, Any] | None, palette: Palette) -> None:
        """« Mets « Volpi Plomberie » en vert », dans le texte et les tableaux."""
        def poser(run: Any, couleur: str) -> None:
            run.font.color.rgb = RGBColor.from_string(couleur)

        cellules = [c for table in doc.tables for ligne in table.rows for c in ligne.cells]
        for paragraphe in [*doc.paragraphs, *(p for cellule in cellules for p in cellule.paragraphs)]:
            colorer_les_passages(paragraphe, style, palette.fond, poser)

    @staticmethod
    def _poser_le_fond(doc: Any, couleur: str) -> None:
        """« Fond crème » : la couleur de page de Word, celle que la retouche pose déjà dans un fichier joint."""
        page = OxmlElement("w:background")
        page.set(qn("w:color"), couleur)
        doc.element.insert(0, page)
        reglages, montrer = doc.settings.element, OxmlElement("w:displayBackgroundShape")
        # L'ordre du schéma : après l'affichage et le zoom.
        rang = max((i + 1 for i, e in enumerate(reglages) if e.tag in (qn("w:writeProtection"), qn("w:view"), qn("w:zoom"))), default=0)
        reglages.insert(rang, montrer)

    @staticmethod
    def _au_milieu_de_la_page(doc: Any) -> None:
        for section in doc.sections:
            proprietes = section._sectPr
            place = proprietes.find(qn("w:vAlign"))
            if place is None:
                place = OxmlElement("w:vAlign")
                # L'ordre du schéma : après les colonnes, avant la grille.
                grille = proprietes.find(qn("w:docGrid"))
                if grille is not None:
                    grille.addprevious(place)
                else:
                    proprietes.append(place)
            place.set(qn("w:val"), "center")

    @staticmethod
    def _centrer(doc: Any, centre: str) -> None:
        """« Centre tout » : le texte, les titres et les tableaux ; « centre le titre » : lui seul."""
        paragraphes = [p for p in doc.paragraphs if centre == "tout" or p.style.name in ("Title", "Heading 1")]
        if centre == "titre":
            paragraphes = paragraphes[:1]
        else:
            for table in doc.tables:
                table.alignment = WD_TABLE_ALIGNMENT.CENTER
                paragraphes += [p for ligne in table.rows for cellule in ligne.cells for p in cellule.paragraphs]
        for paragraphe in paragraphes:
            paragraphe.alignment = WD_ALIGN_PARAGRAPH.CENTER

    def _setup_styles(self, doc: Any, palette: Palette | None = None, corps: float | None = None) -> None:
        """Page A4, polices et couleurs du document, dans les styles : ce que
        la personne ajoute ensuite dans Word suit la même mise en forme."""
        palette = palette or palette_des_pages(None)
        charte = charte_enregistree()
        for section in doc.sections:
            section.page_width, section.page_height = Mm(210), Mm(297)
            marges = charte.margins_cm if charte else None
            section.top_margin = Cm(marges.top if marges else 2.0)
            section.bottom_margin = Cm(marges.bottom if marges else 1.8)
            section.left_margin = Cm(marges.left if marges else 2.3)
            section.right_margin = Cm(marges.right if marges else 2.3)

        styles = doc.styles
        normal = styles["Normal"]
        normal.font.name = palette.police_corps
        normal.font.size = Pt(corps or (charte.body_size_pt if charte else 11))
        # « Gros caractères » : les titres grandissent avec le texte, un peu moins.
        echelle = 1 + (corps / 11 - 1) * 0.75 if corps else 1.0
        normal.font.color.rgb = RGBColor.from_string(palette.texte)
        normal.paragraph_format.space_after = Pt(7)
        normal.paragraph_format.line_spacing = 1.12
        for nom in ("List Bullet", "List Number", "List Bullet 2"):
            if nom in styles and nom == "List Bullet 2":
                styles[nom].paragraph_format.space_after = Pt(3)
            elif nom in styles:
                liste = styles[nom].paragraph_format
                liste.space_after = Pt(3)
                if corps:
                    # Le retrait suit la taille : « 1. » ne colle pas au texte.
                    liste.left_indent, liste.first_line_indent = Pt(corps * 1.7), Pt(-corps * 1.7)

        if corps:
            # Le retrait des puces et des numéros vit aussi dans la numérotation.
            retrait = str(round(corps * 1.7 * 20))
            for niveau in doc.part.numbering_part.element.iter(qn("w:lvl")):
                if niveau.get(qn("w:ilvl")) == "0" and (propre := niveau.find(qn("w:pPr"))) is not None:
                    for taquets in propre.findall(qn("w:tabs")):
                        propre.remove(taquets)
                    if (bord := propre.find(qn("w:ind"))) is not None:
                        bord.set(qn("w:left"), retrait)
                        bord.set(qn("w:hanging"), retrait)

        for nom, taille, teinte, avant, apres in (
            ("Title", 26, palette.titre, 0, 10), ("Heading 1", 18, palette.titre, 18, 6),
            # « Rose poudré et doré » : la seconde couleur se voit aussi, aux sous-titres et sous le titre.
            ("Heading 2", 15, lisible_sur(palette.seconde, palette.fond) if palette.seconde else palette.accent_texte, 14, 5), ("Heading 3", 12.5, palette.titre, 10, 3),
            ("Heading 4", 11, palette.accent_texte, 8, 2),
        ):
            if nom not in styles:
                continue
            style = styles[nom]
            # Le thème du modèle python-docx impose sa police aux titres :
            # la police nommée ne s'applique qu'une fois ces renvois retirés.
            police = style.element.get_or_add_rPr().get_or_add_rFonts()
            for attribut in list(police.attrib):
                del police.attrib[attribut]
            for attribut in ("ascii", "hAnsi", "cs", "eastAsia"):
                police.set(qn(f"w:{attribut}"), palette.police_titre)
            style.font.size = Pt(round(taille * echelle * 2) / 2)
            style.font.bold = True
            style.font.color.rgb = RGBColor.from_string(teinte)
            style.paragraph_format.space_before = Pt(avant)
            style.paragraph_format.space_after = Pt(apres)
            style.paragraph_format.keep_with_next = True
            if nom == "Title":
                # Le filet bleu du modèle, à la couleur du document.
                for bord in style.element.iter(qn("w:bottom")):
                    bord.set(qn("w:color"), palette.seconde or palette.accent)
                    for attribut in ("themeColor", "themeTint", "themeShade"):
                        bord.attrib.pop(qn(f"w:{attribut}"), None)

    @staticmethod
    def _titre_sur_une_ligne(doc: Any) -> None:
        """Un titre qui déborde d'un mot se réduit un peu, plutôt que de
        laisser ce mot seul sur une seconde ligne."""
        from reportlab.pdfbase.pdfmetrics import stringWidth

        style, section = doc.styles["Title"], doc.sections[0]
        utile = (section.page_width - section.left_margin - section.right_margin) / 12700
        for paragraphe in [p for p in doc.paragraphs[:3] if p.style.name == "Title"]:
            taille = float(style.font.size.pt)
            large = stringWidth(paragraphe.text, "Helvetica-Bold", taille) * 0.97
            if utile < large <= utile * 1.35:
                for run in paragraphe.runs:
                    run.font.size = Pt(math.floor(taille * utile / large * 2) / 2)

    @staticmethod
    def _resserrer(doc: Any) -> list[Any]:
        """« **Date :** … » puis « **Lieu :** … » : un seul bloc de repères,
        pas un paragraphe espacé par ligne."""
        def repere(paragraphe: Any) -> bool:
            premier = paragraphe.runs[0] if paragraphe.runs else None
            return bool(
                premier is not None and premier.bold and paragraphe.style.name == "Normal"
                and len(paragraphe.text) <= 160 and re.match(r"^[^:]{2,40}:", paragraphe.text)
                and ":" in premier.text + (paragraphe.runs[1].text[:2] if len(paragraphe.runs) > 1 else ""))

        paragraphes = doc.paragraphs
        for avant, apres in zip(paragraphes, paragraphes[1:], strict=False):
            if repere(avant) and repere(apres) and avant._p.getnext() is apres._p:
                avant.paragraph_format.space_after = Pt(1)
            if avant.style.name.startswith("List") and not apres.style.name.startswith("List"):
                avant.paragraph_format.space_after = Pt(8)
        # Une ligne ne reste pas seule sur la dernière page.
        for paragraphe in [p for p in paragraphes if p.text.strip()][-3:-1]:
            paragraphe.paragraph_format.keep_with_next = True
        # La mise en page Markdown ne conserve pas les lignes vides entre
        # deux paragraphes. Réserver la place au bas de chaque bloc à signer.
        signature = re.compile(r"^(?:(?:nom|date|cachet) et )?signatures?\b(?! (?:électronique|numérique))", re.I)
        emplacements = []
        prochaine: int | None = None
        for i in reversed(range(len(paragraphes))):
            p = paragraphes[i]
            ligne = p.text.strip()
            titre = p.style.name.startswith("Heading")
            emplacement = len(ligne) <= 90 and signature.match(ligne) and not ligne.endswith((".", "!", "?"))
            if titre:
                # Les champs d’identité peuvent séparer le titre de la ligne à signer.
                fin, prochaine = prochaine, None
                if emplacement and fin is not None:
                    for j in reversed(range(i + 1, fin)):
                        champ = paragraphes[j]
                        if len(champ.text) > 90 or champ._p.getnext() is not paragraphes[j + 1]._p:
                            break
                        champ.paragraph_format.keep_with_next = True
                    continue
            elif emplacement:
                prochaine = i
            if not emplacement:
                continue
            p.paragraph_format.space_after = Cm(2.4)
            emplacements.append(p)
        return emplacements[::-1]

    def controler_livrable(self, chemin: Path, *, du_code: bool) -> list[str]:
        """Relance 0.91 : le Word du code python-docx (macOS et Windows)
        perd ses `**gras**` littéraux et ses lignes `---`.

        Le repli les interprète déjà (`markdown_docx`) ; le code écrivait
        parfois le Markdown tel quel dans un paragraphe ou une cellule.
        Réparé, jamais refusé : rien de faux dans le fond du document.
        """
        if not du_code:
            return []
        doc = Document(str(chemin))
        modifie = logo_word(doc)
        for paragraphe in list(doc.paragraphs):
            if _SEPARATEUR_LITTERAL_RE.match(paragraphe.text) and not paragraphe.runs[1:]:
                paragraphe._element.getparent().remove(paragraphe._element)
                modifie = True
            elif _gras_litteral_repare(paragraphe):
                modifie = True
        for table in doc.tables:
            for ligne in table.rows:
                for cellule in ligne.cells:
                    for paragraphe in cellule.paragraphs:
                        if _SEPARATEUR_LITTERAL_RE.match(paragraphe.text):
                            for run in paragraphe.runs:
                                run.text = ""
                            modifie = True
                        elif _gras_litteral_repare(paragraphe):
                            modifie = True
        if modifie:
            doc.save(str(chemin))
        return []

    def _texte_court_voulu(self, contenu: str, metadata: dict[str, Any]) -> bool:
        """0.94 : « FERMÉ » sur une affiche, « Le four est à rendre propre. » sur une feuille : refusés après l'accord. Une phrase
        qui présente le document ou pose une question n'en est pas le contenu."""
        texte = contenu.strip()
        if not re.search(r"\w", texte) or contenu_ressemble_a_du_python(texte):
            return False
        return metadata.get("_affiche") is True or not _PHRASE_D_ANNONCE.search(texte)

    def _minimum_du_repli(self, contenu: str) -> int | None:
        """0.91 : quand le Markdown porte son titre, il n'est plus posé deux
        fois ; le seuil compte donc ce doublon en moins, pour accepter
        exactement les contenus d'avant (« # Doc » + un paragraphe)."""
        if self._titre_en_tete(retirer_code_python(contenu)) is not None:
            return int(MIN_CONTENT_ELEMENTS["docx"]) - 1
        return None

    @staticmethod
    def _titre_en_tete(contenu: str) -> str | None:
        """Texte du `# Titre` qui ouvre le Markdown, sinon None."""
        for ligne in contenu.splitlines():
            ligne = ligne.strip()
            if not ligne:
                continue
            if ligne.startswith("# "):
                return texte_de_titre(ligne[2:]) or None
            return None
        return None

    @staticmethod
    def _titre_sous_une_adresse(contenu: str, titre: str | None) -> str | None:
        """0.93 : « Atelier Fictif, 3 rue des Lilas » puis « # Contrat » : le titre est là,
        sous l'en-tête recopié. Le poser au-dessus l'imprimait deux fois."""
        lignes = [ligne.strip() for ligne in contenu.splitlines() if ligne.strip()][:7]
        for rang, ligne in enumerate(lignes):
            if ligne.startswith("# "):
                lu = texte_de_titre(ligne[2:])
                return lu if rang and meme_titre(lu, texte_de_titre(titre or "")) else None
            if ligne.startswith(("#", "|", "-", "*")) and not ligne.startswith("**") or len(ligne) > 120:
                return None
        return None

    def _add_content(
        self, doc: Any, content: str, *, titre_deja_pose: bool = True, palette: Palette | None = None
    ) -> None:
        """
        Parse le contenu Markdown et l'ajoute au document.

        0.91 : l'analyseur « simplifié » d'ici collait les cellules d'un
        tableau par tabulation, imprimait « --- » et les astérisques du gras
        (les cinq Word relus après les testeurs du 06/12). Le rendu complet
        de `markdown_docx` (vrais tableaux Word, séparateurs ignorés, gras
        interprété) sert désormais aussi le chat, sans le profil d'export
        de l'Atelier : le pied de page reste celui du skill.

        Args:
            doc: Document Word
            content: Contenu en format Markdown
            titre_deja_pose: le titre du document est déjà écrit ; un `# `
                devient alors un titre de niveau 1.
        """
        # Retire le Python (clôturé ET orphelin) sans avaler la prose qui
        # suit une fence jamais refermée (BUG-135 + revue 30/08 finding 2).
        # Toutes les lignes ``` restantes sont retirées avec lui.
        content = retirer_code_python(content)
        profil = ExportProfile()
        if palette is not None:
            profil = ExportProfile(title_color=f"#{palette.titre}", heading_font=palette.police_titre[:64])
        ajouter_markdown(
            doc, content, profil, titre_deja_pose=titre_deja_pose, palette=palette
        )

    def _add_formatted_text(self, para, text: str) -> None:
        """
        Ajoute du texte formaté (gras, italique) à un paragraphe.

        Args:
            para: Paragraphe Word
            text: Texte avec formatage Markdown
        """
        # Pattern pour **gras**, *italique*, `code`
        pattern = r'(\*\*.*?\*\*|\*.*?\*|`.*?`|[^*`]+)'
        parts = re.findall(pattern, montants_insecables(text) if len(text) > 24 else text)

        for part in parts:
            if part.startswith('**') and part.endswith('**'):
                run = para.add_run(part[2:-2])
                run.bold = True
            elif part.startswith('*') and part.endswith('*'):
                run = para.add_run(part[1:-1])
                run.italic = True
            elif part.startswith('`') and part.endswith('`'):
                run = para.add_run(part[1:-1])
                run.font.name = "Consolas"
                run.font.size = Pt(10)
            else:
                para.add_run(part)

    def _add_footer(self, doc: Any, palette: Palette) -> None:
        """La mention de l'IA en pied de page."""
        section = doc.sections[-1]
        footer = section.footer
        footer.is_linked_to_previous = False

        para = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER

        run = para.add_run("Rédigé avec l’IA de THÉRÈSE")
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor.from_string(palette.doux)
        run.font.italic = True
