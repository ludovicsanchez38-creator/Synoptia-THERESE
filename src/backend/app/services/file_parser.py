"""
THÉRÈSE v2 - File Parser Service

Extracts text content from various file types for indexing.
"""

import json
import logging
import mimetypes
import re
from codecs import BOM_UTF16_BE, BOM_UTF16_LE, BOM_UTF32_LE
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path
from typing import Any, BinaryIO, Generator

logger = logging.getLogger(__name__)

MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 Mo
ERREUR_TAILLE_FICHIER = "Le fichier dépasse la limite de 50 Mo"

MAX_PDF_PAGES = 100
# Inventaire des capacités du 13/08/2026 : le PDF était plafonné à 100 pages et
# le CSV à 500 lignes, chacun avec une mention de troncature. Le tableur, lui,
# parcourait TOUTES les feuilles et TOUTES les lignes sans borne — un classeur
# de plusieurs dizaines de milliers de lignes produisait un texte énorme, lent
# à découper et coûteux à envoyer, sans que rien ne le signale.
MAX_XLSX_LIGNES = 2000
#: Avec l'en-tête : `retouche/texte_csv.py` (_LIGNES_LUES) garde telles quelles les lignes au-delà, que le modèle n'a pas vues.
MAX_CSV_LIGNES = 502
# Formats de pourcentage simples d'Excel et de THÉRÈSE. Un signe entre
# guillemets ou précédé d'une barre oblique inverse reste du texte.
# L'espace devant « % » s'écrit nue, échappée (Excel et LibreOffice en français) ou entre guillemets.
_FORMAT_XLSX_POURCENTAGE = re.compile(r'''0(?:\.(0+))?(?:\\?\s|"\s*")*%''')
# Formats monétaires à une section, avec un symbole visible ou une devise Excel
# entre crochets. Un marqueur de langue sans devise ne rend pas un montant monétaire.
_SYMBOLE_MONETAIRE_XLSX = r"[$€£¥₹₽₩]"
_DEVISE_XLSX = (
    rf'(?:\[\$(?:{_SYMBOLE_MONETAIRE_XLSX}|[A-Z]{{3}})(?:-[A-Za-z0-9-]+)?\]'
    rf'|"[ \u00a0\u202f]*{_SYMBOLE_MONETAIRE_XLSX}[ \u00a0\u202f]*"|\\?{_SYMBOLE_MONETAIRE_XLSX})'
)
_ESPACE_FORMAT_XLSX = r"(?:\\?[ \u00a0\u202f])*"
_FORMAT_XLSX_MONETAIRE = re.compile(
    rf"(?P<prefixe>{_DEVISE_XLSX})?(?P<espace_prefixe>{_ESPACE_FORMAT_XLSX})"
    r"(?P<groupement>#,##)?0(?:\.(?P<decimales>0{1,30}))?"
    rf"{_ESPACE_FORMAT_XLSX}(?P<suffixe>{_DEVISE_XLSX})?"
)

# B-1160 : bornes avant toute expansion des fusions de tableaux DOCX.
MAX_DOCX_COLONNES = 128
MAX_DOCX_CELLULES = 25_000  # Budget du document, tableaux imbriqués compris.
AVIS_DOCX_TRONQUE = "[DOCX tronqué : tableau trop volumineux, certaines cellules n'ont pas été lues.]"


# Supported extensions
#
# Inventaire des capacités du 13/08/2026 : six extensions étaient acceptées à
# l'indexation sans figurer ici. Le contrôle d'entrée les laissait passer, le
# parseur ne savait pas quoi en faire, et l'indexation « réussissait » sur un
# contenu vide sans que rien ne le signale. Ce sont pourtant des fichiers texte,
# que lire ne demande aucune bibliothèque — seulement de les déclarer.
TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".rst", ".log",
    ".cfg", ".conf", ".ini", ".org", ".tex",
}
CODE_EXTENSIONS = {
    ".scala",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".html",
    ".css",
    ".scss",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".xml",
    ".sql",
    ".sh",
    ".bash",
    ".zsh",
    ".fish",
    ".r",
    ".rs",
    ".go",
    ".java",
    ".c",
    ".cpp",
    ".h",
    ".hpp",
    ".swift",
    ".kt",
    ".rb",
    ".php",
    ".lua",
    ".vim",
    ".el",
}
#: Un classeur à macros se lit comme un .xlsx : la macro n'est ni lue ni lancée.
CLASSEUR_A_MACROS = ".xlsm"
PRESENTATION_EXTENSIONS = {".pptx", CLASSEUR_A_MACROS}
CSV_EXTENSIONS = {".csv", ".tsv"}
#: Un mail enregistré depuis Thunderbird, Apple Mail, Gmail ou le nouvel Outlook.
MAIL_ENREGISTRE = ".eml"
#: Une page de PDF qui n'est qu'une image. Lue comme une page, elle ne se fait plus oublier.
PAGE_EN_IMAGE = "[Page en image : son texte n'a pas été lu.]"
#: Au-dessous, un logo ; au-dessus, une page numérisée ou photographiée.
_PIXELS_D_UNE_PAGE = 800_000



#: Les formats d'Office d'avant 2007, d'OpenDocument et les fichiers à macros : le geste qui les rend lisibles.
_FORMATS_ANCIENS = {
    ".doc": ".docx", ".odt": ".docx", ".rtf": ".docx", ".docm": ".docx", ".xls": ".xlsx", ".ods": ".xlsx", ".xlsb": ".xlsx",
    ".ppt": ".pptx", ".odp": ".pptx", ".pptm": ".pptx",
}
#: La photo d'un iPhone, un scan : « vide », disait l'avis, « joins une version en texte brut ».
_PHOTOS_ILLISIBLES = frozenset({".heic", ".heif", ".tif", ".tiff", ".bmp", ".avif"})


class ErreurTailleFichier(ValueError):
    """Dépassement de taille, distingué des autres erreurs d'extraction."""


class AvisTailleFichier(str):
    """Avis de taille affichable, identifié sans analyser son libellé."""


class AvisLectureFichier(str):
    """Document non lu : avis conservé dans le chat et transmis au modèle."""


def _pdf_protege(path: Path) -> bool:
    try:
        from pypdf import PdfReader

        lecteur = PdfReader(path)
        return bool(lecteur.is_encrypted and not lecteur.decrypt(""))
    except Exception:  # noqa: BLE001 - un autre défaut garde l'avis général
        return False


def avis_sans_texte(path: Path) -> AvisLectureFichier:
    if path.suffix.lower() == ".pdf" and _pdf_protege(path):
        return AvisLectureFichier(
            f"« {path.name} » est protégé par un mot de passe : je ne peux pas l'ouvrir. Ouvre-le dans ton lecteur PDF, "
            "imprime-le vers un nouveau PDF sans mot de passe, puis joins cette copie."
        )
    if path.suffix.lower() == ".msg":
        return AvisLectureFichier(
            f"Je ne sais pas lire « {path.name} », le format propre à Outlook. Dans Outlook, ouvre ce mail, choisis "
            "« Enregistrer sous » au format texte (.txt), puis joins ce fichier. Sa pièce jointe se joint à part."
        )
    if path.suffix.lower() == ".pdf":
        return AvisLectureFichier(
            f"Le document « {path.name} » ne contient aucun texte exploitable. "
            "Il peut s'agir d'un PDF scanné. Utilise une version avec du texte "
            "sélectionnable (reconnaissance de texte), ou joins les pages en images "
            "JPEG ou PNG avec un modèle capable de lire les images."
        )
    if path.suffix.lower() in _PHOTOS_ILLISIBLES:
        return AvisLectureFichier(
            f"« {path.name} » est une image dans un format que je ne lis pas. Enregistre-la en JPEG ou en PNG, puis joins-la de nouveau. "
            "Pour les prochaines photos d'un iPhone : Réglages, Appareil photo, Formats, « Le plus compatible »."
        )
    if actuel := _FORMATS_ANCIENS.get(path.suffix.lower()):
        return AvisLectureFichier(
            f"Je ne sais pas lire « {path.name} » dans ce format. Ouvre-le dans ton logiciel habituel, "
            f"choisis « Enregistrer sous » au format {actuel}, puis joins le nouveau fichier."
        )
    return AvisLectureFichier(
        f"Le document « {path.name} » est vide ou son texte ne peut pas être extrait. "
        "Vérifie son contenu et joins une version lisible, par exemple en texte brut."
    )


def extract_text(file_path: Path, premiere_page: int = 1) -> str | None:
    """
    Extract text content from a file.

    Args:
        file_path: Path to the file
        premiere_page: PDF seulement, la page où commencer (au-delà des cent premières)

    Returns:
        Extracted text or None if unsupported/error
    """
    if not file_path.exists():
        logger.warning(f"File not found: {file_path}")
        return None

    # Vérification de la taille maximale (SEC-016, PERF-009)
    file_size = file_path.stat().st_size
    if file_size > MAX_FILE_SIZE_BYTES:
        raise ErreurTailleFichier(ERREUR_TAILLE_FICHIER)

    ext = file_path.suffix.lower()

    try:
        # Text and code files
        if ext in TEXT_EXTENSIONS or ext in CODE_EXTENSIONS:
            return _extract_plain_text(file_path)

        # CSV files
        if ext in CSV_EXTENSIONS:
            return _extract_csv(file_path)

        # PDF files
        if ext == ".pdf":
            return _extract_pdf(file_path, premiere_page)

        if ext == MAIL_ENREGISTRE:
            return _extract_eml(file_path)

        # Word documents
        #
        # Contre-vérification de la revue : `.doc` était routé ici alors que
        # python-docx ne lit QUE l'OOXML. Le vieux format binaire levait donc
        # une exception, avalée plus bas, et le fichier était indexé à vide.
        # C'était la quatorzième extension illisible, celle que l'inventaire
        # avait manquée.
        if ext == ".docx":
            return _extract_docx(file_path, inclure_entetes_et_pieds=True)

        # Excel spreadsheets
        if ext in (".xlsx", CLASSEUR_A_MACROS):
            return _extract_xlsx(file_path)

        # Présentations
        if ext in PRESENTATION_EXTENSIONS:
            return _extract_pptx(file_path)

        # Unsupported
        logger.warning(f"Unsupported file type: {ext}")
        return None

    except Exception as e:
        logger.error(f"Error extracting text from {file_path}: {e}")
        return None


def _extract_plain_text(file_path: Path) -> str:
    """Lit le texte Unicode et les anciens encodages occidentaux."""
    with file_path.open("rb") as fichier:
        debut = fichier.read(4)
    # L'export « Texte Unicode » indique l'ordre des octets dans le BOM.
    # Le BOM UTF-32 little-endian commence par les mêmes deux octets.
    if debut != BOM_UTF32_LE and debut.startswith((BOM_UTF16_LE, BOM_UTF16_BE)):
        return file_path.read_text(encoding="utf-16")

    for encoding in ("utf-8", "cp1252"):
        try:
            return file_path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue

    # Latin-1 accepte tous les octets. En premier, il masquerait notamment
    # le symbole euro et les apostrophes des exports Windows.
    return file_path.read_text(encoding="latin-1")


def _ligne_de_tableur(cellules: Iterable[str]) -> str:
    # Garder les retours à la ligne et les barres dans leur cellule,
    # au lieu de les faire passer pour des séparateurs du tableau.
    return " | ".join(
        json.dumps(cellule, ensure_ascii=False) if re.search(r'[|"\r\n\t]', cellule) else cellule
        for cellule in cellules
    )


def separateur_du_csv(text: str, suffixe: str) -> str:
    """Le signe qui sépare les colonnes, lu comme THÉRÈSE le montre au modèle."""
    import csv

    text = text.removeprefix("\ufeff")
    separateur = "\t" if suffixe.lower() == ".tsv" else ","
    if separateur == ",":
        # Si les lignes n’ont pas toutes leurs cellules, l’en-tête peut
        # encore départager un export Excel français et un CSV à virgules.
        echantillon = text[:8192].lstrip("\n")
        for extrait in (echantillon, echantillon.partition("\n")[0]):
            try:
                separateur = csv.Sniffer().sniff(extrait, delimiters=",;\t").delimiter
                break
            except csv.Error:
                continue
    return separateur


def _extract_csv(file_path: Path) -> str:
    """Extract text from CSV files."""
    import csv
    from io import StringIO

    text = _extract_plain_text(file_path).removeprefix("\ufeff")
    separateur = separateur_du_csv(text, file_path.suffix)
    reader = csv.reader(StringIO(text), delimiter=separateur)

    lines = []
    total = 0
    for i, row in enumerate(reader):
        total += 1
        if i >= MAX_CSV_LIGNES:
            continue
        lines.append(_ligne_de_tableur(row))
        if i == 0:
            lines.append("-" * 40)
    if total > MAX_CSV_LIGNES:
        lines.append(_tableur_tronque(MAX_CSV_LIGNES - 1, total - 1))

    return "\n".join(lines)


def _tableur_tronque(lues: int, total: int) -> str:
    """Annoncé dans le texte lui-même, comme pour le PDF : le modèle et la personne savent ce qui manque."""
    return f"[Tableur tronqué : {lues} lignes transmises sur {total}. Les suivantes n'ont pas été lues.]"


def _en_image(page: Any, texte: str) -> bool:
    """Une page numérisée, avec au plus le tampon du scanner. Un devis à logo garde son texte et ne dit rien."""
    if len(texte.strip()) >= 60:
        return False
    try:
        objets = (page.get("/Resources") or {}).get("/XObject") or {}
        images = [x for nom in objets if (x := objets[nom].get_object()).get("/Subtype") == "/Image"]
        if any(int(x.get("/Width", 0)) * int(x.get("/Height", 0)) >= _PIXELS_D_UNE_PAGE for x in images):
            return True
        if texte.strip():
            return False
        # Sans un mot : une image en bandes, ou un texte dessiné trait par trait. Une page blanche, elle, ne contient presque rien.
        contenu = page.get_contents()
        return bool(images) or contenu is not None and len(contenu.get_data()) > 3000
    except Exception:  # noqa: BLE001 - une page mal formée se lit comme avant
        return False


def _extract_eml(file_path: Path) -> str:
    """Un mail enregistré : qui écrit, à qui, quand, son texte, puis chaque pièce jointe lisible sous son nom."""
    from email import policy
    from email.parser import BytesParser
    from tempfile import TemporaryDirectory

    from app.services.html_sanitizer import texte_du_mail

    with file_path.open("rb") as brut:
        mail = BytesParser(policy=policy.default).parse(brut)
    lignes = [f"{libelle} : {valeur}" for libelle, champ in (
        ("De", "from"), ("À", "to"), ("Copie", "cc"), ("Répondre à", "reply-to"), ("Date", "date"), ("Objet", "subject")) if (valeur := mail.get(champ))]
    corps = mail.get_body(preferencelist=("plain", "html"))
    texte = ""
    if corps is not None:
        try:
            texte = str(corps.get_content())
        except (LookupError, UnicodeError):  # Un encodage que Python ne connaît pas : le mail se lit quand même.
            brute = corps.get_payload(decode=True)
            texte = (brute if isinstance(brute, bytes) else b"").decode("cp1252", errors="replace")
        if corps.get_content_subtype() == "html":
            texte = texte_du_mail(texte)
    morceaux = ["\n".join(lignes), texte.strip()]
    for numero, piece in enumerate(mail.iter_attachments(), start=1):
        if piece.get_content_maintype() == "image" and (piece.get("content-id") or piece.get_content_disposition() != "attachment"):
            continue  # Le logo d'une signature n'est pas une pièce jointe.
        nom = Path(str(piece.get_filename() or f"piece-{numero}").replace("\\", "/")).name
        contenu = None
        if Path(nom).suffix.lower() != MAIL_ENREGISTRE and not piece.is_multipart() and isinstance(octets := piece.get_payload(decode=True), bytes) and octets:
            with TemporaryDirectory(prefix="therese-mail-") as dossier:
                copie = Path(dossier) / f"piece{Path(nom).suffix.lower()}"
                copie.write_bytes(octets)
                contenu = extract_text(copie)
        # Les pages de la pièce ne sont pas celles du mail.
        contenu = re.sub(r"^--- Page (\d+) ---$", r"[page \1]", contenu or "", flags=re.MULTILINE).strip()
        morceaux.append(f"[Pièce jointe : {nom}]\n" + (contenu or "[Son contenu n'a pas été lu : enregistre cette pièce et joins-la à part.]"))
    return "\n\n".join(m for m in morceaux if m)


def _extract_pdf(file_path: Path, premiere_page: int = 1) -> str:
    """Extract text from PDF files using pypdf."""
    try:
        from pypdf import PdfReader
    except ImportError:
        logger.warning("pypdf not installed, cannot extract PDF")
        return "[PDF extraction unavailable - install pypdf]"

    reader = PdfReader(file_path)
    total_pages = len(reader.pages)
    debut = max(1, premiere_page) - 1
    pages_to_process = min(total_pages, debut + MAX_PDF_PAGES)
    text_parts = []
    lisible = False

    for i in range(debut, pages_to_process):
        try:
            text = reader.pages[i].extract_text() or ""
        except Exception as e:
            logger.warning(f"Error extracting page {i + 1}: {e}")
            continue
        lisible |= bool(text.strip())
        if _en_image(reader.pages[i], text):
            text = f"{text.strip()}\n{PAGE_EN_IMAGE}".strip()
        if text.strip():
            text_parts.append(f"--- Page {i + 1} ---\n{text}")

    # Rien que des images : l'appelant dit quoi faire d'un document numérisé.
    result = "\n\n".join(text_parts) if lisible else ""

    if result and total_pages > pages_to_process:
        logger.info(f"PDF tronqué : {total_pages} pages, {pages_to_process - debut} traitées")
        result += f"\n\n[{total_pages} pages au total]\n[... tronqué à {pages_to_process} pages]"

    return result


def _extract_docx(file_path: Path | BinaryIO, *, inclure_entetes_et_pieds: bool = False) -> str:
    """Extrait le corps du Word et, pour la lecture de fichiers, ses notes et ses bandeaux."""
    try:
        from docx import Document
    except ImportError:
        logger.warning("python-docx not installed, cannot extract DOCX")
        return "[DOCX extraction unavailable - install python-docx]"

    from zipfile import ZipFile

    from app.services.images_word import images_declarees

    # Ouvrir le Word avant de charger les services de retouche. Le pic mémoire
    # du décodage de milliers de tableaux doit rester sous la limite du lecteur.
    with ZipFile(file_path) as archive:
        corrige = images_declarees(archive)
    doc = Document(corrige or (str(file_path) if isinstance(file_path, Path) else file_path))

    from app.services.retouche.numerotation import Numerotation
    from app.services.retouche.texte_xml import cases_du_rang, rangs_du_tableau, zones_de_texte
    from docx.enum.section import WD_HEADER_FOOTER
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.oxml import parse_xml
    from docx.oxml.ns import qn
    from docx.oxml.text.hyperlink import CT_Hyperlink
    from docx.oxml.text.run import CT_R
    from docx.oxml.xmlchemy import BaseOxmlElement
    from docx.parts.hdrftr import FooterPart, HeaderPart
    from docx.table import Table, _Cell
    from docx.types import ProvidesStoryPart
    from lxml.etree import XMLSyntaxError

    numerotation = Numerotation(doc)
    notes_par_renvoi: dict[str, tuple[str, dict[str, BaseOxmlElement]]] = {}
    if inclure_entetes_et_pieds:
        for type_relation, balise, libelle in (
            (RELATIONSHIP_TYPE.FOOTNOTES, "w:footnote", "Note de bas de page"),
            (RELATIONSHIP_TYPE.ENDNOTES, "w:endnote", "Note de fin"),
        ):
            try:
                partie_notes = doc.part.part_related_by(type_relation)
                racine_notes = parse_xml(partie_notes.blob)
            except KeyError:
                continue  # Ce type de notes peut être absent du document.
            except (ValueError, XMLSyntaxError):
                logger.warning("Impossible de lire la rubrique « %s » du document Word.", libelle)
                continue
            notes: dict[str, BaseOxmlElement] = {}
            for note in racine_notes.iterchildren(qn(balise)):
                identifiant = note.get(qn("w:id"))
                if identifiant is not None and note.get(qn("w:type")) in (None, "normal"):
                    notes[identifiant] = note
            if notes:
                notes_par_renvoi[qn(f"{balise}Reference")] = (libelle, notes)

    cellules_lues = 0
    avis_emis = False
    _ENVELOPPES_DE_TEXTE = {qn(x) for x in ("w:ins", "w:moveTo", "w:fldSimple", "w:smartTag", "w:customXml")}

    def fragments_de_paragraphe(element: BaseOxmlElement) -> Iterable[str]:
        for enfant in element.iterchildren():
            if isinstance(enfant, (CT_R, CT_Hyperlink)):
                yield enfant.text
            elif enfant.tag in _ENVELOPPES_DE_TEXTE:
                # Une insertion suivie, un champ de fusion : du texte courant du paragraphe.
                yield from fragments_de_paragraphe(enfant)
            elif enfant.tag == qn("w:sdt"):
                # La valeur affichée du champ est dans son contenu, à la place du champ.
                for contenu in enfant.iterchildren(qn("w:sdtContent")):
                    yield from fragments_de_paragraphe(contenu)

    def extraire_blocs(
        element: BaseOxmlElement, parent: ProvidesStoryPart, *, lire_notes: bool = False,
    ) -> str:
        nonlocal cellules_lues, avis_emis
        morceaux: list[str] = []
        for enfant in element.iterchildren():
            if enfant.tag == qn("w:p"):
                # Une adresse dans une zone de texte : la personne la voit, elle se lit donc aussi.
                for zone in zones_de_texte(enfant):
                    if texte := extraire_blocs(zone, parent):
                        morceaux.append(texte)
                texte = "".join(fragments_de_paragraphe(enfant))
                if marque := numerotation.marque(enfant):
                    texte = f"{marque} {texte}".rstrip()  # « 2.3 », que Word calcule et n'écrit pas.
                if texte.strip():
                    morceaux.append(texte)
                if lire_notes:
                    for renvoi in enfant.xpath("./w:r/w:footnoteReference | ./w:r/w:endnoteReference"):
                        rubrique = notes_par_renvoi.get(renvoi.tag)
                        if rubrique is None:
                            continue
                        libelle, notes = rubrique
                        note = notes.pop(renvoi.get(qn("w:id"), ""), None)
                        if note is not None and (contenu := extraire_blocs(note, doc)):
                            morceaux.append(f"[{libelle}] {contenu}")
            elif enfant.tag in {qn("w:sdt"), qn("w:sdtContent")}:
                texte = extraire_blocs(enfant, parent, lire_notes=lire_notes)
                if texte.strip():
                    morceaux.append(texte)
            elif enfant.tag == qn("w:tbl"):
                if cellules_lues >= MAX_DOCX_CELLULES:
                    if not avis_emis:
                        morceaux.append(AVIS_DOCX_TRONQUE)
                        avis_emis = True
                    continue
                tableau = Table(enfant, parent)
                tronque = False
                for ligne in rangs_du_tableau(tableau._tbl):
                    if next(ligne.iter(qn("w:tbl")), None) is not None:
                        # Des tableaux posés côte à côte dans une ligne de mise en page : chacun se lit à son tour.
                        for tc in cases_du_rang(ligne):
                            if cellules_lues < MAX_DOCX_CELLULES and (contenu := extraire_blocs(tc, _Cell(tc, tableau), lire_notes=lire_notes)):
                                morceaux.append(contenu)
                        continue
                    cellules: list[str] = []
                    colonnes = 0
                    colonnes_vides = 0
                    for tc in cases_du_rang(ligne):
                        span = tc.grid_span
                        colonnes += span
                        if not 1 <= span <= MAX_DOCX_COLONNES or colonnes > MAX_DOCX_COLONNES or cellules_lues >= MAX_DOCX_CELLULES:
                            tronque = True
                            break
                        cellules_lues += 1
                        # Décaler la prochaine valeur sans répéter le texte fusionné
                        # ni ajouter de cases vides en fin de ligne.
                        if tc.vMerge == "continue":
                            colonnes_vides += span
                            continue
                        cellules.extend([""] * colonnes_vides)
                        contenu = extraire_blocs(tc, _Cell(tc, tableau), lire_notes=lire_notes)
                        # Deux lignes dans une case : sans marque, la ligne du tableau se coupe en deux.
                        cellules.append(re.sub(r"\s*\n\s*", "<br>", contenu.strip()))
                        colonnes_vides = span - 1
                    if cellules:
                        morceaux.append("\t".join(cellules))
                    if tronque:
                        break
                if tronque and not avis_emis:
                    morceaux.append(AVIS_DOCX_TRONQUE)
                    avis_emis = True
        return "\n\n".join(morceaux)

    corps = extraire_blocs(doc.element.body, doc, lire_notes=bool(notes_par_renvoi))
    if not inclure_entetes_et_pieds:
        return corps

    blocs = [corps] if corps else []
    parties_lues: set[str] = set()
    references_heritees: dict[tuple[str, WD_HEADER_FOOTER], str] = {}
    pages_paires = doc.settings.odd_and_even_pages_header_footer
    for numero, section in enumerate(doc.element.sectPr_lst, start=1):
        variantes = (
            (WD_HEADER_FOOTER.PRIMARY, "", True),
            (WD_HEADER_FOOTER.FIRST_PAGE, " de première page", section.titlePg_val),
            (WD_HEADER_FOOTER.EVEN_PAGE, " de page paire", pages_paires),
        )
        for variante, suffixe, active in variantes:
            references = (
                ("En-tête", section.get_headerReference(variante)),
                ("Pied de page", section.get_footerReference(variante)),
            )
            for libelle, reference in references:
                cle = (libelle, variante)
                # Une définition inactive peut être réutilisée par une section suivante.
                if reference is not None:
                    references_heritees[cle] = reference.rId
                relation = references_heritees.get(cle)
                if not active or relation is None or relation in parties_lues:
                    continue
                partie = doc.part.related_parts.get(relation)
                if isinstance(partie, (HeaderPart, FooterPart)):
                    parties_lues.add(relation)
                    if texte := extraire_blocs(partie.element, partie):
                        blocs.append(f"[{libelle}{suffixe}, section {numero}]\n{texte}")
    return "\n\n".join(blocs)


def _extract_pptx(file_path: Path) -> str:
    """Extrait le texte d'une présentation, diapositive par diapositive.

    `python-pptx` est déjà une dépendance du projet (génération de documents) :
    accepter un .pptx à l'indexation sans jamais l'extraire n'avait donc aucune
    raison technique. Les zones de texte, y compris les formes groupées,
    les tableaux et les notes du présentateur sont inclus.
    """
    from app.services.retouche.graphique import lire_un_graphique
    from app.services.retouche.schema import lire as lire_un_schema
    from pptx import Presentation
    from pptx.shapes.autoshape import Shape
    from pptx.shapes.base import BaseShape
    from pptx.shapes.graphfrm import GraphicFrame
    from pptx.shapes.group import GroupShape

    def formes_de_contenu(formes: Iterable[BaseShape]) -> Generator[BaseShape, None, None]:
        for forme in formes:
            if isinstance(forme, GroupShape):
                yield from formes_de_contenu(forme.shapes)
            else:
                yield forme

    presentation = Presentation(str(file_path))
    morceaux: list[str] = []

    for numero, diapositive in enumerate(presentation.slides, start=1):
        lignes: list[str] = []
        for forme in formes_de_contenu(diapositive.shapes):
            if isinstance(forme, Shape):
                # Un retour à l'intérieur d'un paragraphe : python-pptx le rend par une tabulation verticale.
                texte = forme.text_frame.text.replace("\v", "\n").strip()
                if texte:
                    lignes.append(texte)
            elif isinstance(forme, GraphicFrame) and forme.has_table:
                for ligne in forme.table.rows:
                    cellules: list[str] = []
                    for cellule in ligne.cells:
                        texte = "" if cellule.is_spanned else cellule.text.replace("\t", " ")
                        cellules.append(" ".join(texte.splitlines()).strip())
                    if any(cellules):
                        lignes.append("\t".join(cellules))
            elif isinstance(forme, GraphicFrame) and forme.has_chart:
                # Les valeurs d'un graphique, écrites comme THÉRÈSE les demande au modèle.
                lignes += lire_un_graphique(forme.chart)
            elif isinstance(forme, GraphicFrame):
                lignes += lire_un_schema(forme._element, diapositive)  # Organigramme, étapes : un SmartArt.
        notes = ""
        if diapositive.has_notes_slide:
            zone_de_notes = diapositive.notes_slide.notes_text_frame
            if zone_de_notes is not None:
                notes = zone_de_notes.text.replace("\v", "\n").strip()
        if not lignes and not notes:
            continue
        bloc = f"--- Diapositive {numero} ---"
        if lignes:
            bloc += "\n" + "\n".join(lignes)
        if notes:
            bloc += f"\n[Notes] {notes}"
        morceaux.append(bloc)

    return "\n\n".join(morceaux)


def _montant_xlsx(valeur: int | float, format_cellule: str) -> str | None:
    format_montant = _FORMAT_XLSX_MONETAIRE.fullmatch(format_cellule)
    if not format_montant:
        return None
    prefixe, suffixe = format_montant["prefixe"], format_montant["suffixe"]
    if bool(prefixe) == bool(suffixe):
        return None

    jeton = prefixe or suffixe
    devise = jeton.removeprefix("[$").partition("-")[0].strip(']"\\ \u00a0\u202f')
    decimales = len(format_montant["decimales"] or "")
    groupement = "," if format_montant["groupement"] else ""
    with localcontext(rounding=ROUND_HALF_UP):
        montant = Decimal(str(valeur)).copy_abs()
        nombre = f"{montant:{groupement}.{decimales}f}".replace(",", "\u202f").replace(".", ",")
    signe = "-" if valeur < 0 else ""
    if prefixe:
        espace = " " if format_montant["espace_prefixe"] or len(devise) > 1 else ""
        return f"{signe}{devise}{espace}{nombre}"
    return f"{signe}{nombre} {devise}"


def _valeur_xlsx(valeur: object, format_cellule: str | None) -> str:
    from app.services.retouche.affichage import heure_affichee, masque_de_chiffres

    if valeur is None:
        return ""
    heure: str | None = heure_affichee(valeur) or masque_de_chiffres(valeur, format_cellule)
    if heure is not None:
        return heure  # « 80:00 » pour une durée, « 04 92 00 33 33 » pour un téléphone.
    if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
        format_taux = _FORMAT_XLSX_POURCENTAGE.fullmatch(format_cellule or "")
        if format_taux:
            decimales = len(format_taux[1] or "")
            # Comme dans le tableur, 2,5 % affiché sans décimale donne 3 %.
            with localcontext(rounding=ROUND_HALF_UP):
                taux = Decimal(str(valeur)).scaleb(2)
                return f"{taux:.{decimales}f}".replace(".", ",") + " %"
        if format_cellule and re.fullmatch(r"0{2,}", format_cellule):
            # Un code affiché sur cinq chiffres garde ses zéros en tête.
            entier = int(Decimal(str(valeur)).to_integral_value(rounding=ROUND_HALF_UP))
            signe = "-" if entier < 0 else ""
            return f"{signe}{abs(entier):0{len(format_cellule)}d}"
        if format_cellule and (montant := _montant_xlsx(valeur, format_cellule)) is not None:
            return montant
    return str(valeur)


def _parts_des_feuilles(tailles: list[int], plafond: int) -> list[int]:
    parts = [0] * len(tailles)
    reste = plafond
    for rang, feuille in enumerate(sorted(range(len(tailles)), key=lambda f: tailles[f])):
        parts[feuille] = min(tailles[feuille], reste // (len(tailles) - rang))
        reste -= parts[feuille]
    return parts


def _extract_xlsx(file_path: Path) -> str:
    """Extrait le contenu d'un fichier Excel en format texte tabulaire."""
    try:
        from openpyxl import load_workbook
    except ImportError:
        logger.warning("openpyxl not installed, cannot extract XLSX")
        return "[XLSX extraction unavailable - install openpyxl]"

    from app.services.retouche.affichage import cases_repetees
    from app.services.retouche.calcul import masques, valeurs_manquantes
    from openpyxl.utils import get_column_letter

    manquantes = valeurs_manquantes(file_path)
    wb = load_workbook(file_path, read_only=True, data_only=True)
    output: list[str] = []
    lignes_lues = 0
    lignes_ignorees = 0
    # 0.94 : douze mois de ventes, et les derniers restaient vides. Chaque feuille a sa part, les petites laissent la leur aux grandes.
    tailles = [ws.max_row if ws.max_row is not None else sum(1 for _ in ws.iter_rows(values_only=True)) for ws in wb.worksheets]
    parts = _parts_des_feuilles(tailles, MAX_XLSX_LIGNES)

    # Les onglets de graphique ne contiennent pas de cellules à parcourir.
    for ws, part in zip(wb.worksheets, parts, strict=True):
        ignorees_ici = 0
        output.append(f"## Feuille : {ws.title}\n")
        with wb._archive.open(ws._worksheet_path) as brut:
            xml = brut.read(8_000_000)
        cachees = [get_column_letter(a) if a == b else f"{get_column_letter(a)} à {get_column_letter(b)}" for a, b in masques(ws, xml[:200_000])]
        fusions = [x.decode() for x in re.findall(rb'<mergeCell ref="([A-Z0-9:]+)"', xml)]
        if cachees or ws.sheet_state != "visible":
            quoi = "Cette feuille est masquée" if ws.sheet_state != "visible" else f"Colonnes masquées dans ce fichier : {', '.join(cachees)}"
            output.append(f"[{quoi}. Rien de masqué ne va dans un document neuf sans le dire à l'utilisateur.]\n")
        rangees: list[tuple[str, ...]] = []
        for numero, row in enumerate(ws.iter_rows(), 1):
            if numero > part:
                ignorees_ici += 1
                continue
            valeurs = [
                _valeur_xlsx(manquantes.get((ws.title, numero, colonne)) if cellule.value is None else cellule.value,
                             getattr(cellule, "number_format", None))
                for colonne, cellule in enumerate(row, 1)]
            rangees.append(tuple(valeurs))
            for (_, colonne), (_, porteuse) in cases_repetees(
                    [x for x in fusions if re.fullmatch(rf"[A-Z]+{numero}:[A-Z]+{numero}", x)],
                    lambda r, c, lues=rangees: lues[r - 1][c - 1] if c <= len(lues[r - 1]) else "").items():
                if colonne <= len(valeurs):
                    valeurs[colonne - 1] = valeurs[porteuse - 1]
            output.append(_ligne_de_tableur(valeurs))
            lignes_lues += 1
        if ignorees_ici and len(tailles) > 1:
            output.append(f"[Feuille « {ws.title} » : {part} lignes transmises sur {part + ignorees_ici}.]")
        lignes_ignorees += ignorees_ici
    wb.close()

    if lignes_ignorees:
        # Annoncé dans le texte lui-même, comme pour le PDF et le CSV : le
        # modèle doit pouvoir dire à l'utilisateur qu'il n'a pas tout vu.
        output.append(_tableur_tronque(lignes_lues, lignes_lues + lignes_ignorees))
        logger.info(
            "XLSX tronqué : %d lignes transmises, %d ignorées",
            lignes_lues, lignes_ignorees,
        )

    return "\n".join(output)


def _decouper_les_paves(paragraphs: list[str], chunk_size: int) -> list[str]:
    """Cycle 6 (secondes lectures) : un paragraphe plus long que la taille de
    fragment (ou un fichier sans ligne vide) était émis entier, chevauchement
    en plus, et partait tel quel à l'embedding. Il est découpé à la phrase, au
    mot, puis au caractère, sans jamais dépasser `chunk_size`."""
    resultat: list[str] = []
    for para in paragraphs:
        if len(para) <= chunk_size:
            resultat.append(para)
            continue
        morceaux = re.split(r"(?<=[.!?])\s+", para)
        courant = ""
        for morceau in morceaux:
            while len(morceau) > chunk_size:
                # Une « phrase » plus longue que le fragment : au mot, sinon au caractère.
                coupe = morceau.rfind(" ", 0, chunk_size)
                if coupe <= 0:
                    coupe = chunk_size
                if courant:
                    resultat.append(courant)
                    courant = ""
                resultat.append(morceau[:coupe].strip())
                morceau = morceau[coupe:].strip()
            if not morceau:
                continue
            if courant and len(courant) + 1 + len(morceau) > chunk_size:
                resultat.append(courant)
                courant = morceau
            else:
                courant = f"{courant} {morceau}".strip() if courant else morceau
        if courant:
            resultat.append(courant)
    return resultat


def chunk_text(
    text: str,
    chunk_size: int = 1000,
    overlap: int = 200,
    separator: str = "\n\n",
) -> Generator[str, None, None]:
    """
    Split text into overlapping chunks for embedding.

    Args:
        text: Text to chunk
        chunk_size: Target size of each chunk (characters)
        overlap: Overlap between chunks
        separator: Preferred split point

    Yields:
        Text chunks
    """
    if len(text) <= chunk_size:
        yield text
        return

    # Try to split on paragraphs first
    paragraphs = _decouper_les_paves(text.split(separator), chunk_size)

    current_chunk = ""
    for para in paragraphs:
        # If adding this paragraph exceeds chunk_size, yield current and start new
        if len(current_chunk) + len(para) + len(separator) > chunk_size:
            if current_chunk:
                yield current_chunk.strip()

            # Start new chunk with overlap from previous
            if len(current_chunk) > overlap:
                # Take last `overlap` characters
                current_chunk = current_chunk[-overlap:] + separator + para
            else:
                current_chunk = para
        else:
            if current_chunk:
                current_chunk += separator + para
            else:
                current_chunk = para

    # Yield remaining
    if current_chunk.strip():
        yield current_chunk.strip()


def get_file_metadata(file_path: Path) -> dict:
    """
    Get metadata about a file.

    Args:
        file_path: Path to file

    Returns:
        Dict with file metadata
    """
    stat = file_path.stat()
    mime_type, _ = mimetypes.guess_type(str(file_path))

    return {
        "name": file_path.name,
        "extension": file_path.suffix.lower(),
        "size": stat.st_size,
        "mime_type": mime_type,
        "modified_at": stat.st_mtime,
    }
