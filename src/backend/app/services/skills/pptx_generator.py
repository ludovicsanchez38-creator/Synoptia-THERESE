"""
THERESE v2 - PowerPoint Generator Skill

Génère des présentations PowerPoint (.pptx) avec le style Synoptia.
Approche code-execution avec fallback parser legacy.
"""

import logging
import math
import re
from pathlib import Path
from typing import Any

from app.services.demande_comprise import REPRISES
from app.services.notes_du_logiciel import retirer_notes_du_logiciel
from app.services.skills.base import FileFormat, SkillParams, SkillResult
from app.services.skills.code_executor import CodeGenSkill, LivrableInexploitable
from app.services.skills.demande_de_document import nombre_de_diapositives
from app.services.skills.guides_de_format import GUIDE_POWERPOINT
from app.services.skills.logo_office import logo_powerpoint
from app.services.skills.marques_document import est_un_saut_de_page
from app.services.skills.pptx_composition import (
    MAX_LIGNES_DE_TABLEAU,
    ChiffreEnTitre,
    Composition,
    PointNumerote,
    composer,
    est_un_chiffre,
    etendue_du_tableau,
    graphiques_annonces,
    sans_marques,
)
from app.services.skills.pptx_mise_en_page import (
    Toile,
    couleur,
    dessiner,
    ecrire_texte_formate,
    lignes_estimees,
    poser_puce,
    preparer_les_modeles,
)
from app.services.skills.prompts_de_code import PROMPTS
from app.services.style_document import (
    PALETTE_PAR_DEFAUT,
    POLICE_DES_DIAPOSITIVES,
    Palette,
    colorer_les_passages,
    palette_des_diapositives,
)
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.util import Inches, Pt

logger = logging.getLogger(__name__)


# Palette Synoptia
SYNOPTIA_COLORS = {
    "background": RGBColor(0x0B, 0x12, 0x26),
    "surface": RGBColor(0x13, 0x1B, 0x35),
    "text": RGBColor(0xE6, 0xED, 0xF7),
    "muted": RGBColor(0xA9, 0xB8, 0xD8),
    "primary": RGBColor(0x17, 0x33, 0xA6),
    "accent_cyan": RGBColor(0x22, 0xD3, 0xEE),
    "accent_magenta": RGBColor(0xE1, 0x1D, 0x8D),
}


#: « Voici la présentation demandée : » : le modèle parle, ce n'est pas une couverture.
_ANNONCE_RE = re.compile(r"\A\W*(?:voici|voil[àa]|je\b|j['’]ai\b|bien s[ûu]r|d['’]accord|parfait)|:\s*\Z", re.IGNORECASE)
_TITRE_DIESE_RE = re.compile(r"^#{1,3}\s+(.+?)\s*$")
_TITRE_GRAS_RE = re.compile(r"^(?:\*\*|__)(.+?)(?:\*\*|__)\s*:?\s*$")
# 0.91 (testeurs du 06/12) : « Diapo 3 — Contexte », « Slide 2 - Offre »,
# « Diapositive 4 : Prix ». Le préfixe restait dans le titre affiché, et une
# ligne « Slide 2 — Titre » écrite sans `##` devenait un simple point.
_PREFIXE_DIAPO = r"(?:diapo(?:sitive)?|slide)\s*(?:n[°o]\s*)?\d+"
_PREFIXE_DIAPO_RE = re.compile(
    rf"^{_PREFIXE_DIAPO}\s*(?:[-\u2013\u2014:.)]\s*|$)", re.IGNORECASE
)
_TITRE_NUMEROTE_RE = re.compile(
    rf"^(?:\*\*|__)?{_PREFIXE_DIAPO}\s*[-\u2013\u2014:.)]\s*(?P<titre>.+?)"
    r"(?:\*\*|__)?\s*:?\s*$",
    re.IGNORECASE,
)
_SOURCE_EN_CLAIR_RE = re.compile(r"^(?P<titre>[^\n]*?\w[^\n]*?)\s*:\s*(?P<url>https?://[^\s)\]]+)\s*$")
# 0.91 (personas du 07/12) : « Sources », « 7. Sources », « Sources et points
# de vigilance » sont la diapositive des sources.
_TITRE_SOURCES_RE = re.compile(r"^\s*(?:\d+\s*[.)]\s*)?sources?\b", re.IGNORECASE)
# Quatrième vague (Karim, Mistral, 08/12) : « Diapositive 1 — Titre et contexte ».
_TITRE_DE_COUVERTURE_RE = re.compile(
    r"^\s*(?:page de )?(?:titre|couverture)(?: de la présentation)?"
    r"(?:\s+et\s+(?P<reste>[^\W\d_][\w' -]{2,40}))?\s*$", re.IGNORECASE
)
_MOT_DE_TITRE_RE = re.compile(r"[^\W_]{3,}")
_ENTREE_DE_SOURCE_RE = re.compile(
    r"https?://|\b[\w-]+\.(?:gouv\.fr|fr|com|org|net|eu|io)\b|^\s*(?:[-*]\s*)?sources?\b", re.IGNORECASE
)
def _sans_prefixe_diapo(titre: str) -> str:
    """« Diapo 3 — Contexte » -> « Contexte » ; « Diapo 3 » seul reste tel quel."""
    entier = re.fullmatch(r"(\*\*|__)(.+)\1", titre)
    if entier:
        titre = entier.group(2).strip()
    reste = _PREFIXE_DIAPO_RE.sub("", titre, count=1).strip()
    return reste or titre


def _titre_de_diapositive(ligne: str) -> str | None:
    """B-1457 : `#`, `##`, `###`, une ligne entièrement en gras, et (0.91)
    une ligne « Slide N — Titre » ; le préfixe « Diapo N » est retiré."""
    for motif in (_TITRE_DIESE_RE, _TITRE_GRAS_RE):
        trouve = motif.match(ligne)
        if trouve:
            titre = trouve.group(1).strip().rstrip(":").strip()
            titre = _sans_prefixe_diapo(titre)
            return titre or None
    trouve = _TITRE_NUMEROTE_RE.match(ligne)
    if trouve:
        return trouve.group("titre").strip().rstrip(":").strip() or None
    return None


def _niveau_de_diese(ligne: str) -> int:
    """2 pour « ## Titre », 3 pour « ### Titre », 0 pour un titre en gras."""
    trouve = re.match(r"\s*(#{1,6})\s", ligne)
    return len(trouve.group(1)) if trouve else 0


def _niveau_de_titre(ligne: str) -> int:
    """Profondeur d'un titre lu : nombre de « # » ; 4 pour une ligne en gras
    (un sous-titre, plus profond que tout « # ») ; 0 pour « Diapositive N — … »,
    qui est toujours une diapositive et jamais un sous-titre."""
    ligne = ligne.strip()
    if _TITRE_NUMEROTE_RE.match(ligne):
        return 0
    niveau = _niveau_de_diese(ligne)
    if niveau:
        return niveau
    trouve = _TITRE_GRAS_RE.match(ligne)
    if trouve and not _PREFIXE_DIAPO_RE.match(trouve.group(1).strip()):
        return 4
    return 0


def _plus_profond(ligne: str, niveau: int) -> bool:
    """Le titre de cette ligne est-il un sous-titre d'un titre de ce niveau ?"""
    lu = _niveau_de_titre(ligne)
    return lu != 0 and lu > niveau


def _avec_niveau(lots: list[dict[str, Any]], niveau: int | None) -> list[dict[str, Any]]:
    for lot in lots:
        lot["niveau"] = niveau
    return lots


def _ligne_de_sous_titre(point: str) -> bool:
    """« **Trois messages** » : un sous-titre écrit dans le corps."""
    return bool(re.fullmatch(r"\*\*[^*\n]+\*\*", point.strip()))


_LIGNE_NUMEROTEE_RE = re.compile(
    rf"^\s*(?:#{{1,6}}\s+)?(?:\*\*|__)?\s*(?:\d{{1,2}}\s*[.)](?!\d)|{_PREFIXE_DIAPO})", re.IGNORECASE
)


def _ligne_numerotee(ligne: str) -> bool:
    """« ## 5. France 2030 », « # Diapositive 3 — … », « **2) Offre** »."""
    return bool(_LIGNE_NUMEROTEE_RE.match(ligne))


def _ligne_de_couverture_en_gras(ligne: str) -> bool:
    """Sixième vague : « **KB Conseil — 8 décembre 2026** », une ligne courte
    entièrement en gras, sans numéro, qui n'ouvre pas les Sources."""
    trouve = _TITRE_GRAS_RE.match(ligne.strip())
    return bool(
        trouve
        and len(trouve.group(1)) <= 100
        and not _ligne_numerotee(ligne)
        and not _TITRE_SOURCES_RE.match(trouve.group(1))
    )


def _rattacher_les_titres_de_partie(slides: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Quatrième vague (Karim, 08/12) : un titre de partie sans corps ne fait
    plus une diapositive. Kimi écrivait sept parties (« 1. L'essentiel pour le
    CODIR »…) suivies chacune d'une ou deux diapositives : 21 pour 8, dont 7
    au titre seul. Mistral, « Calendrier indicatif 2026 et recommandations »
    seul, puis deux diapositives. La partie reprend ce qui la suit : ses
    sous-titres (plus profonds, ou sa « (suite) ») passent dans son corps, en
    gras, avec leurs points ; sans sous-titre plus profond, la diapositive
    suivante seule. La couverture (première diapositive) et les Sources ne
    sont jamais une partie ; la hauteur coupe ensuite si besoin."""
    resultat: list[dict[str, Any]] = []
    i = 0
    while i < len(slides):
        partie = slides[i]
        if (
            i == 0
            or partie["points"]
            or i + 1 >= len(slides)
            or _TITRE_SOURCES_RE.match(partie["title"])
            or _TITRE_SOURCES_RE.match(slides[i + 1]["title"])
        ):
            resultat.append(partie)
            i += 1
            continue
        niveau = partie.get("niveau")
        enfants: list[dict[str, Any]] = []
        j = i + 1
        while j < len(slides) and not _TITRE_SOURCES_RE.match(slides[j]["title"]):
            suivante = slides[j]
            suite = suivante["title"] == _titre_de_suite(partie["title"])
            lu = suivante.get("niveau")
            if not suite and not (niveau is not None and lu and lu > niveau):
                break
            enfants.append(suivante)
            j += 1
        if not enfants:
            enfants, j = [slides[i + 1]], i + 2
        points: list[str] = []
        for enfant in enfants:
            if enfant["title"] != _titre_de_suite(partie["title"]):
                points.append(f"**{enfant['title']}**")
            points.extend(enfant["points"])
        resultat.append({**partie, "points": points})
        i = j
    return resultat


def _en_lots(titre: str, points: list[str]) -> list[dict[str, Any]]:
    """Une diapositive par titre, toutes ses puces (avant, `points[:6]` les
    jetait au-delà de six).

    Seconde vague (07/12) : la coupe à six puces ajoutait une « (suite) »
    d'une ligne que le modèle n'avait pas annoncée (Synthetic, 9 pour 8). Seule
    la hauteur réelle coupe désormais (`_tenir_dans_les_diapositives`).
    Dans les Sources, « Titre : https://… » devient un lien qui n'affiche que
    son titre (Camille : dix adresses en clair sortaient par le bas).
    """
    if _TITRE_SOURCES_RE.match(titre):
        points = [
            _SOURCE_EN_CLAIR_RE.sub(
                lambda m: f"[{m['titre'].replace('[', '(').replace(']', ')')}]({m['url']})", p)
            if "](" not in p else p
            for p in points
        ]
        points = [_adresses_longues_en_site(_adresse_nue_en_lien(p)) for p in points]
    else:
        # Cinquième vague : la liste « Sources : » écrite dans une diapositive
        # de contenu ; une entrée qui est une adresse devient un lien.
        dans_une_liste = False
        sortie: list[str] = []
        for p in points:
            if _LIBELLE_DE_LIENS_RE.match(p):
                dans_une_liste = True
                sortie.append(p)
                continue
            lien = _adresse_en_tete_en_lien(p)
            if lien == p and dans_une_liste and "://" not in p:
                lien = _adresse_nue_en_lien(p)
            dans_une_liste = dans_une_liste and (lien != p or "://" in p)
            sortie.append(lien)
        points = sortie
    return [{"title": titre, "points": points}]


# Quatrième vague (Camille, Kimi, 08/12) : « Aides à l'embauche… —
# entreprendre.service-public.gouv.fr/vosdroits/F23556 », écrit sans
# « https:// » : la diapositive Sources n'avait plus aucun lien cliquable.
_ADRESSE_NUE_RE = re.compile(
    r"(?:^|\s)(?:[\u2014\u2013:-]\s*)?((?:[a-z0-9-]+\.)+(?:gouv\.fr|fr|com|org|net|eu|io|info)(?:/[^\s)\]]*)?)\s*[.;]?\s*$",
    re.IGNORECASE,
)


_TLD = r"(?:gouv\.fr|fr|com|org|net|eu|io|info|be|ch|ai|co)"
# « bpifrance.fr/catalogue-offres/pret-vert », « ademe.fr / Catalogue des aides » :
# l'entrée commence par l'adresse, seule ou suivie d'un titre.
_ADRESSE_EN_TETE_RE = re.compile(
    rf"^\s*(?P<adresse>(?:www\.)?(?:[a-z0-9-]+\.)+{_TLD}(?:/[^\s)\]]*)?)"
    r"\s*(?:(?:\s[/\u2014\u2013:-]|,)\s+\S.*)?$",
    re.IGNORECASE,
)
_LIBELLE_DE_LIENS_RE = re.compile(
    r"^\s*(?:\*\*|__)?(?:sources?|liens?(?: utiles)?|références?|pour aller plus loin)"
    r"\s*:?\s*(?:\*\*|__)?\s*:?\s*$",
    re.IGNORECASE,
)


def _adresse_en_tete_en_lien(point: str) -> str:
    """Cinquième vague : une entrée qui commence par une adresse sans
    « https:// » (seule, ou « domaine.fr / titre ») devient un lien vers elle ;
    tout le texte de l'entrée reste affiché."""
    if "](" in point or "://" in point:
        return point
    trouve = _ADRESSE_EN_TETE_RE.match(point)
    if not trouve:
        return point
    texte = point.strip().replace("[", "(").replace("]", ")")
    return f"[{texte}](https://{_hote_en_minuscules(trouve.group('adresse').rstrip('.,;:/'))})"


def _hote_en_minuscules(adresse: str) -> str:
    """« Service-Public.fr/x » -> « service-public.fr/x » (le chemin garde sa casse)."""
    hote, barre, chemin = adresse.partition("/")
    return hote.lower() + barre + chemin


def _adresse_nue_en_lien(point: str) -> str:
    """Une entrée de Sources qui porte une adresse sans « https:// » devient
    un lien vers cette adresse ; l'entrée garde son texte. L'adresse doit
    finir l'entrée (« titre — site.fr/page ») : une note qui cite un site au
    milieu d'une phrase reste du texte, comme une entrée sans adresse
    (« Légifrance »). Aucune adresse inventée."""
    if "](" in point or "://" in point:
        return point
    if _adresse_en_tete_en_lien(point) != point:
        return _adresse_en_tete_en_lien(point)
    trouve = _ADRESSE_NUE_RE.search(point)
    if not trouve:
        return point
    texte = point.strip().replace("[", "(").replace("]", ")")
    return f"[{texte}](https://{_hote_en_minuscules(trouve.group(1).rstrip('.,;:'))})"


_ADRESSE_DANS_UNE_ENTREE_RE = re.compile(r"(?<![(\[])\bhttps?://[^\s<>()\[\]«»\"]*[^\s<>()\[\]«»\".,;:!?']")


def _adresses_longues_en_site(entree: str) -> str:
    """Sixième vague (Karim, Mistral, 08/12) : « Relance des appels… :
    https://www.ademe.fr/presse/… et https://www.economie.gouv.fr/… » prenait
    quatre lignes de la diapositive Sources. Dans une entrée qui a du texte,
    l'adresse en clair s'affiche par son site, et reste un lien vers la page.
    Une entrée qui n'est qu'une adresse la garde entière."""
    if _REFERENCE_RE.match(entree):
        return entree
    hors_liens = _LIEN_MARKDOWN_RE.sub(lambda m: "\x01" * len(m.group(0)), entree)
    morceaux, debut = [], 0
    for trouve in _ADRESSE_DANS_UNE_ENTREE_RE.finditer(hors_liens):
        morceaux += [entree[debut:trouve.start()], f"[{_hote(trouve.group(0))}]({trouve.group(0)})"]
        debut = trouve.end()
    return "".join(morceaux) + entree[debut:]


def _titre_de_suite(titre: str) -> str:
    base = re.sub(r"\s*\(suite\)$", "", titre).strip()
    return f"{base} (suite)" if base else ""


def _cle_de_titre(titre: str) -> str:
    return re.sub(r"[\W_]+", "", titre.casefold())


def _sans_italique(texte: str) -> str:
    entier = re.fullmatch(r"\s*(\*{1,2}|_{1,2})(.+?)\1\s*", texte)
    return entier.group(2).strip() if entier else texte.strip()


def _separer_titre(
    slides: list[dict[str, Any]], titre_demande: str | None
) -> tuple[str, str | None, list[dict[str, Any]]]:
    """0.91 : la première diapositive du modèle n'est plus doublée.

    Le prompt Markdown fait du premier `##` (et de son sous-titre en
    italique) la diapositive de titre ; le générateur posait en plus la
    sienne : le titre sortait deux fois, le sous-titre en puce. La première
    diapositive devient la page de titre quand elle n'a pas de puce, ou une
    seule (sous-titre en italique, ou même titre que celui demandé).
    """
    titre = (titre_demande or "").strip()
    if len(slides) > 1:
        premiere = slides[0]
        points = premiere["points"]
        cle, cle_demandee = _cle_de_titre(premiere["title"]), _cle_de_titre(titre)
        meme_titre = bool(titre) and cle == cle_demandee
        mots = {m.casefold() for m in _MOT_DE_TITRE_RE.findall(premiere["title"])}
        mots_demandes = {m.casefold() for m in _MOT_DE_TITRE_RE.findall(titre)}
        # 0.91 (personas du 07/12) : « Aides à l'embauche… » pour un titre
        # demandé « Aides à l'embauche… - Réunion des associés », suivi de
        # deux lignes de couverture, sortait en diapositive 2 sous le même
        # titre ; un titre contenu dans l'autre est le même titre.
        # Mistral (essai du 07/12) : « Diapositive 1 — Titre » suivi du titre
        # en première ligne ; Synthetic : « en France — 2026 » pour « — France, 2026 ».
        titre_contenu = bool(mots and mots_demandes) and (mots <= mots_demandes or mots_demandes <= mots)
        # Seconde vague (Camille, Mistral, 07/12) : « # Diapositive 1 — Titre »,
        # puis le titre en gras et trois lignes : quatre lignes dont l'une est
        # le titre. Le titre se retire avant de compter les lignes.
        couverture_lue = _TITRE_DE_COUVERTURE_RE.match(premiere["title"])
        sans_le_titre = [p for p in points if not (
            {m.casefold() for m in _MOT_DE_TITRE_RE.findall(_sans_italique(p))} <= mots_demandes and titre)]
        # Quatrième vague (Karim, Mistral, 08/12) : « Titre et contexte », le
        # titre en gras puis quatre lignes, sortait en couverture PLUS une
        # diapositive 2 qui la répétait. Quatre lignes sans lien vont sur la
        # couverture ; au-delà, la couverture garde le titre et la diapositive
        # devient « Contexte », sans la ligne qui redit le titre.
        if couverture_lue and couverture_lue.group("reste") and titre and (
                len(sans_le_titre) > 4 or any("://" in p for p in sans_le_titre)):
            reste = couverture_lue.group("reste").strip()
            return _sans_seconde_couverture(
                titre, None, [{**premiere, "title": reste[:1].upper() + reste[1:], "points": sans_le_titre},
                              *slides[1:]])
        if couverture_lue and len(sans_le_titre) <= 4:
            points = sans_le_titre
            premiere = {**premiere, "title": titre or (points[0] if points else premiere["title"])}
            mots = mots_demandes or mots
            titre_contenu = True
        sous_titre_italique = len(points) == 1 and _sans_italique(points[0]) != points[0].strip()
        # Quatre lignes au plus sous le titre de la présentation (Synthetic,
        # banc du 07/12 : sous-titre, date, sources, avertissement).
        # Quatrième vague, banc du 08/12 (Kimi) : « # Diapositive 1 — Décarbonation… »,
        # son « ## » et cinq lignes : la couverture du modèle sortait en diapositive 2
        # sous le même titre. Au-delà de quatre lignes, elle reste la couverture si
        # tout tient au-dessus de la mention, sans lien.
        couverture = titre_contenu and (len(points) <= 4 or _tient_en_couverture(titre or premiere["title"], points))
        if premiere["title"] and (
            couverture
            or not points
            or (len(points) == 1 and (meme_titre or sous_titre_italique or not titre))
        ):
            sous_titre = "\n".join(
                _sans_italique(p) for p in points
                if not (titre_contenu and {m.casefold() for m in _MOT_DE_TITRE_RE.findall(p)} <= mots_demandes)
            ) or None
            if not titre:
                return _sans_seconde_couverture(premiere["title"], sous_titre, slides[1:])
            if titre_contenu:
                # Le plus complet des deux, une seule fois.
                titre = titre if len(mots_demandes) >= len(mots) else premiere["title"]
            elif not points:
                sous_titre = premiere["title"]
            elif sous_titre:
                sous_titre = f"{premiere['title']} - {sous_titre}"
            return _sans_seconde_couverture(titre, sous_titre, slides[1:])
    return titre or "Présentation", None, slides


def _tient_en_couverture(titre: str, lignes: list[str]) -> bool:
    """Huit lignes au plus, aucune adresse, et le tout au-dessus de la mention."""
    if not titre or len(lignes) > 8 or any("://" in ligne for ligne in lignes):
        return False
    mise = _mise_en_page_de_couverture(titre, "\n".join(_sans_italique(ligne) for ligne in lignes))
    return bool(mise["haut_sous_titre"] + mise["hauteur_sous_titre"] <= 6.5)


def _sans_seconde_couverture(
    titre: str, sous_titre: str | None, reste: list[dict[str, Any]]
) -> tuple[str, str | None, list[dict[str, Any]]]:
    """Seconde vague (Camille, Mistral, 07/12) : « # Diapositive 1 — Titre »
    seul, puis le titre en gras suivi de trois lignes : ce second bloc
    devenait la diapositive 2, sous le même titre. Une diapositive qui suit
    la couverture sous le titre de la présentation, avec au plus trois lignes
    sans lien, est la fin de la couverture : ses lignes vont en sous-titre."""
    if not reste or sous_titre:
        return titre, sous_titre, reste
    suivante = reste[0]
    mots = {m.casefold() for m in _MOT_DE_TITRE_RE.findall(suivante["title"])}
    mots_du_titre = {m.casefold() for m in _MOT_DE_TITRE_RE.findall(titre)}
    points = suivante.get("points", [])
    if (mots and mots_du_titre and (mots <= mots_du_titre or mots_du_titre <= mots)
            and len(points) <= 3 and not any("://" in p for p in points)):
        return titre, "\n".join(_sans_italique(p) for p in points) or None, reste[1:]
    return titre, sous_titre, reste


# --- 0.91 : géométrie des diapositives de contenu -----------------------------
# Testeurs du 06/12 : un titre de deux lignes passait sous le trait (boîte de
# titre d'un pouce, trait à 1,4 pouce, dans la boîte), et six puces longues à
# 24 pt débordaient en bas. La taille se calcule avant d'écrire : titre réduit
# et trait descendu sous la boîte ; corps réduit jusqu'à 16 pt, puis découpé en
# « (suite) ». Estimation prudente (chasse 0,55 em pour le corps, 0,6 em pour
# le titre en gras) : la police réelle peut manquer sur le poste et être
# remplacée par une plus large.
_LARGEUR_UTILE_PT = (11.833 - 0.2) * 72
_HAUT_DU_TITRE_IN = 0.5
_HAUTEUR_DIAPO_IN = 7.5
_MARGE_BAS_IN = 0.45
_ECART_TRAIT_CORPS_IN = 0.4
_TAILLES_DU_TITRE = ((36, 1), (30, 2), (26, 2), (22, 3))
_TAILLES_DU_CORPS = (24, 22, 20, 18, 16)
_TAILLE_MINIMUM_DU_CORPS = 14
# La plus petite taille admise : une ligne qui n'est qu'une adresse, sur une
# diapositive de contenu (cinquième vague). Jamais sur la diapositive des Sources.
_TAILLE_D_UNE_ADRESSE = 12
_INTERLIGNE_DU_TITRE = 1.4
_CHASSE_SERREE = 0.51


def _retirer_prefixe_du_paragraphe(paragraphe: Any) -> bool:
    """Retire « Slide 2 — » en tête d'un paragraphe, même à cheval sur deux runs."""
    texte = "".join(run.text for run in paragraphe.runs)
    trouve = _PREFIXE_DIAPO_RE.match(texte)
    if not trouve or not texte[trouve.end():].strip():
        return False
    a_retirer = trouve.end()
    for run in paragraphe.runs:
        if a_retirer <= 0:
            break
        coupe = min(a_retirer, len(run.text))
        run.text = run.text[coupe:]
        a_retirer -= coupe
    return True


def _theme_du_fichier(prs: Any, palette: Palette) -> None:
    """Le thème du fichier prend les couleurs et polices de la palette : ce que
    la personne ajoute ensuite dans PowerPoint suit le document.

    Relance 0.91 : PowerPoint colore un lien d'après le thème (`a:hlink`),
    bleu par défaut, illisible sur un fond sombre. Rien ne change si le thème
    n'a pas la forme attendue."""
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT

    teintes = {
        "dk1": palette.texte, "lt1": palette.fond, "dk2": palette.titre, "lt2": palette.surface,
        "accent1": palette.accent, "accent2": palette.accent2, "accent3": palette.doux,
        "hlink": palette.accent_texte, "folHlink": palette.accent_texte,
    }
    try:
        theme = prs.slide_master.part.part_related_by(RT.THEME)
        xml = theme.blob.decode("utf-8")
        for nom, teinte in teintes.items():
            xml = re.sub(rf"<a:{nom}>.*?</a:{nom}>", f'<a:{nom}><a:srgbClr val="{teinte}"/></a:{nom}>', xml, count=1, flags=re.S)
        for zone, police in (("majorFont", palette.police_titre), ("minorFont", palette.police_corps)):
            nom_police = police.replace("&", "").replace('"', "").replace("<", "").replace("\\", "")
            xml = re.sub(rf'(<a:{zone}>\s*<a:latin typeface=")[^"]*', rf"\g<1>{nom_police}", xml, count=1)
        theme._blob = xml.encode("utf-8")
        remplissage = prs.slide_master.background.fill
        remplissage.solid()
        remplissage.fore_color.rgb = couleur(palette.fond)
    except Exception:  # noqa: BLE001 - un thème inattendu ne bloque pas le fichier
        logger.debug("Thème PowerPoint : couleurs non modifiées", exc_info=True)


def _lignes(texte: str, taille: float, chasse: float, largeur: float = _LARGEUR_UTILE_PT) -> int:
    nombre: int = lignes_estimees(texte, taille, chasse, largeur)
    return nombre


def _lignes_du_titre(titre: str, taille: float) -> int:
    """0.93 : mesuré sur Arial gras (même chasse que Helvetica). L'estimation à
    0,6 em comptait deux lignes pour un titre qui tenait sur une, et laissait
    un vide au-dessus de tous les titres. Avec une police plus large, le titre
    déborde vers le haut de la diapositive : il est posé sur son trait."""
    from reportlab.pdfbase.pdfmetrics import stringWidth

    largeur, lignes, courante = _LARGEUR_UTILE_PT / 1.03, 1, ""
    for mot in sans_marques(titre).split():
        essai = f"{courante} {mot}".strip()
        if courante and stringWidth(essai, "Helvetica-Bold", taille) > largeur:
            lignes, courante = lignes + 1, mot
        else:
            courante = essai
    return lignes


def _espace_avant(taille: int, serre: bool = False) -> int:
    # Cinquième vague : au plus petit corps, l'écart entre deux paragraphes
    # passe des deux tiers au tiers de la taille avant toute « (suite) ».
    return round(taille / 3) if serre else round(taille * 2 / 3)


def _mise_en_page_du_titre(titre: str, maximum_commun: int = 36) -> tuple[int, float, float]:
    """(taille en points, hauteur de la boîte, haut du trait), en pouces.

    Un titre qui tient sur une ligne garde 36 pt et son trait à 1,4 pouce.
    """
    taille, lignes = _TAILLES_DU_TITRE[-1][0], _lignes_du_titre(titre, _TAILLES_DU_TITRE[-1][0])
    for candidate, maximum in _TAILLES_DU_TITRE:
        if candidate > maximum_commun:
            continue
        lignes = _lignes_du_titre(titre, candidate)
        taille = candidate
        if lignes <= maximum:
            break
    if taille == 36:
        return 36, 0.85, 1.4
    # Seconde vague : Outfit manque souvent, Noto Sans Bold le remplace et
    # prend 1,36 em par ligne (mesuré) ; 1,4 em pour les titres.
    hauteur = lignes * taille * _INTERLIGNE_DU_TITRE / 72 + 0.15
    return taille, hauteur, _HAUT_DU_TITRE_IN + hauteur + 0.05


_TAILLES_DU_TITRE_DE_COUVERTURE = ((54, 1), (44, 2), (36, 3), (30, 3), (26, 4))
_TAILLES_DU_SOUS_TITRE = ((24, 18), (20, 16), (18, 14))


def _lignes_de_liens(texte: str, taille: float) -> list[str]:
    """Couper une liste de liens entre deux libellés, sans compter les adresses."""
    lignes: list[str] = []
    largeur = 0
    for morceau in re.split(r"(?<=\))\s+(?=[•·|]\s+\[)", texte):
        visible = re.sub(r"\[([^\]\n]+)\]\(https?://[^\s)]+\)", r"\1", morceau)
        if lignes and (largeur + 1 + len(visible)) * taille * 0.55 <= _LARGEUR_UTILE_PT:
            lignes[-1] += " " + morceau
            largeur += 1 + len(visible)
        else:
            lignes.append(morceau)
            largeur = len(visible)
    return lignes


def _mise_en_page_de_couverture(titre: str, sous_titre: str | None) -> dict[str, float]:
    """Seconde vague (Karim, Synthetic, 07/12) : un titre de 64 caractères à
    54 pt passait sur trois lignes et recouvrait le sous-titre, posé à une
    hauteur fixe. Titre réduit selon sa longueur, sous-titre posé sous lui,
    l'ensemble centré au-dessus de la mention (6,6 pouces)."""
    for taille, maximum in _TAILLES_DU_TITRE_DE_COUVERTURE:
        lignes = _lignes(titre, taille, 0.6)
        if lignes <= maximum:
            break
    hauteur_titre = max(lignes * taille * _INTERLIGNE_DU_TITRE / 72 + 0.15, 1.0)
    lignes_sous_titre = (sous_titre or "").split("\n") if sous_titre else []
    for premiere, suivantes in _TAILLES_DU_SOUS_TITRE:
        hauteur_sous_titre = (sum(
            _lignes(ligne, premiere if rang == 0 else suivantes, 0.55) * (premiere if rang == 0 else suivantes)
            for rang, ligne in enumerate(lignes_sous_titre)
        ) * 1.2 / 72 + 0.15) if lignes_sous_titre else 0.0
        total = hauteur_titre + (0.3 + hauteur_sous_titre if lignes_sous_titre else 0.0)
        if total <= 6.0:
            break
    haut_titre = 0.5 + max(0.0, (6.0 - total) / 2)
    return {
        "taille_titre": taille, "haut_titre": haut_titre, "hauteur_titre": hauteur_titre,
        "taille_sous_titre": premiere, "taille_sous_titre_suite": suivantes,
        "haut_sous_titre": haut_titre + hauteur_titre + 0.3, "hauteur_sous_titre": hauteur_sous_titre,
    }


def _hauteur_du_corps_pt(
    points: list[str], taille: int, serre: bool = False,
    largeur: float = _LARGEUR_UTILE_PT, sources: bool = False,
) -> float:
    # Un lien « [titre](url) » n'affiche que son titre. Cinquième vague : au
    # dernier pas avant une « (suite) », la chasse est celle de la police la
    # plus large mesurée sur les textes de la nuit (DejaVu Sans, 0,51 em ;
    # Inter 0,47 à 0,49, Arial et Helvetica 0,44) au lieu de 0,55.
    chasse = _CHASSE_SERREE if serre else 0.55
    total = 0.1 * 72
    for point in points:
        corps = _taille_du_point(point, taille, serre, sources)
        total += _lignes(
            "  " + re.sub(r"\[([^\]\n]+)\]\(https?://[^\s)]+\)", r"\1", point), corps, chasse, largeur
        ) * corps * 1.2 + _espace_avant(taille, serre)
    return total


_REFERENCE_RE = re.compile(r"^\s*(?:https?://\S+|\[[^\]\n]+\]\(https?://[^\s)]+\))\s*$")


def _taille_du_point(point: str, taille: int, serre: bool, sources: bool = False) -> int:
    """Cinquième vague : au dernier pas, une ligne qui n'est qu'une adresse
    (la liste « Sources : » d'une diapositive) passe à 12 pt ; le texte reste
    à 14 pt. Sixième vague : pas sur la diapositive des Sources, qui ne
    descend plus sous 14 pt (elle passe en deux colonnes)."""
    if serre and not sources and _REFERENCE_RE.match(point):
        return min(taille, _TAILLE_D_UNE_ADRESSE)
    return taille


_ECART_DES_COLONNES_IN = 0.4
_LARGEUR_D_UNE_COLONNE_PT = ((11.833 - _ECART_DES_COLONNES_IN) / 2 - 0.2) * 72


def _coupe_en_colonnes(points: list[str], taille: int, serre: bool) -> tuple[int, float]:
    """Rang où commence la seconde colonne, et hauteur de la plus haute."""
    def hauteur(morceau: list[str]) -> float:
        return _hauteur_du_corps_pt(morceau, taille, serre, _LARGEUR_D_UNE_COLONNE_PT, True)

    return min(
        ((rang, max(hauteur(points[:rang]), hauteur(points[rang:]))) for rang in range(1, len(points))),
        key=lambda essai: (essai[1], abs(essai[0] - len(points) / 2)),
        default=(len(points), hauteur(points)),
    )


def _taille_commune_des_titres(titres: list[str]) -> int:
    """Une seule taille de titre dans la présentation : celle du plus long,
    sans descendre pour un titre hors norme."""
    return 30 if any(_mise_en_page_du_titre(titre)[0] < 36 for titre in titres) else 36


def _geometrie(slide_data: dict[str, Any], exact: bool = False) -> dict[str, Any]:
    """Le titre se pose à la même hauteur sur toutes les diapositives
    (`hauteur_titre`), sauf quand le corps a besoin de la place."""
    commune = float(slide_data.get("hauteur_titre") or 0)
    if commune:
        sans = _geometrie({**slide_data, "hauteur_titre": 0}, exact)
        avec = _geometrie_du_corps(slide_data, exact, commune)
        return avec if (avec["taille_corps"], avec["colonnes"]) == (sans["taille_corps"], sans["colonnes"]) else sans
    return _geometrie_du_corps(slide_data, exact, 0)


def _geometrie_du_corps(slide_data: dict[str, Any], exact: bool, commune: float) -> dict[str, Any]:
    taille_titre, hauteur_titre, haut_trait = _mise_en_page_du_titre(
        slide_data["title"], int(slide_data.get("taille_titre") or 36))
    if commune > hauteur_titre:
        hauteur_titre, haut_trait = commune, _HAUT_DU_TITRE_IN + commune + 0.05
    haut_corps = haut_trait + _ECART_TRAIT_CORPS_IN
    hauteur_corps = _HAUTEUR_DIAPO_IN - _MARGE_BAS_IN - haut_corps
    # Seconde vague (Camille, 07/12) : neuf liens et une note tiennent à
    # 14 pt ; la diapositive des sources descend jusque-là avant de se couper.
    # Quatrième vague (Karim, Kimi) : une partie qui regroupe ses sous-titres
    # descendait à 14 pt avant de se couper. Cinquième vague (Karim, 08/12) :
    # toute diapositive fait de même, puis resserre l'écart entre ses
    # paragraphes, avant de naître en « (suite) » (Mistral 10 pour 8, Kimi
    # 9 pour 8). 14 pt reste le plus petit corps d'une diapositive.
    # Sixième vague (Karim, Mistral, 08/12) : seize sources à 12 pt ne se
    # lisaient pas en réunion. La diapositive des Sources ne descend plus
    # sous 14 pt : au-delà, elle passe en deux colonnes, puis se coupe.
    points = slide_data.get("points", [])
    sources = bool(_TITRE_SOURCES_RE.match(slide_data["title"]))
    tailles: tuple[tuple[int, bool], ...] = (
        *((taille, False) for taille in (*_TAILLES_DU_CORPS, _TAILLE_MINIMUM_DU_CORPS)),
        (_TAILLE_MINIMUM_DU_CORPS, True),
        # 0.93 : un nombre exact de diapositives est demandé ; le texte se
        # resserre au lieu d'ouvrir une diapositive de plus.
        *(((12, True), (11, True)) if exact else ()),
    )
    taille_corps, serre = next(
        (
            (taille, serre) for taille, serre in tailles
            if _hauteur_du_corps_pt(points, taille, serre, sources=sources) <= hauteur_corps * 72
        ),
        (None, True),
    )
    colonnes, coupe = 1, len(points)
    if taille_corps is None and (sources or exact) and len(points) > 1:
        for taille, serre_en_colonnes in tailles[2:]:
            rang, plus_haute = _coupe_en_colonnes(points, taille, serre_en_colonnes)
            if plus_haute <= hauteur_corps * 72:
                taille_corps, serre, colonnes, coupe = taille, serre_en_colonnes, 2, rang
                break
    espace = _espace_avant(taille_corps or _TAILLE_MINIMUM_DU_CORPS, serre)
    if taille_corps == _TAILLES_DU_CORPS[0] and 1 < len(points) <= 6:
        # 0.93 : quelques points courts respirent au lieu de se serrer en haut.
        libre = hauteur_corps * 72 - _hauteur_du_corps_pt(points, taille_corps, serre, sources=sources)
        espace += max(0, min(16, round(libre / len(points) * 0.45)))
    return {
        "taille_titre": taille_titre, "hauteur_titre": hauteur_titre,
        "haut_trait": haut_trait, "haut_corps": haut_corps,
        "hauteur_corps": hauteur_corps, "taille_corps": taille_corps,
        "espace_avant": espace, "serre": serre,
        "sources": sources, "colonnes": colonnes, "coupe": coupe,
    }


def _libelle_d_introduction(point: str) -> bool:
    """« Sources : », « Décisions du CODIR : », « **Sous 30 jours :** »."""
    texte = re.sub(r"\*\*|__", "", point).strip()
    return texte.endswith(":") and len(texte) <= 80 and "://" not in texte


def _tenir_dans_les_diapositives(slide_data: dict[str, Any], exact: bool = False) -> list[dict[str, Any]]:
    """Découpe une diapositive trop chargée en « (suite) » plutôt que couper.

    `exact` : le nombre de diapositives est demandé, rien ne se coupe."""
    if exact:
        return [slide_data]
    composition = composer(slide_data["title"], slide_data.get("points", []))
    if composition.genre == "tableau" and (etendue := etendue_du_tableau(slide_data["points"])):
        # 0.94 : un tableau suivi de cinq puces, ou deux tableaux, s'affichait en barres verticales : « | Formule | Prix | ». Le
        # tableau a sa diapositive, avec ce qui le précède ; la suite a la sienne.
        points, (debut, fin) = slide_data["points"], etendue
        if debut + len(points) - fin > 4 or etendue_du_tableau(points[fin:]):
            coupe = debut if debut > 4 else fin
            if 0 < coupe < len(points):
                return [
                    *_tenir_dans_les_diapositives({**slide_data, "points": points[:coupe]}),
                    *_tenir_dans_les_diapositives({**slide_data, "title": _titre_de_suite(slide_data["title"]), "points": points[coupe:]}),
                ]
    if composition.genre == "tableau" and len(composition.tableau) > MAX_LIGNES_DE_TABLEAU + 1:
        return _tableau_en_suites(slide_data, composition)
    if composition.genre != "liste":
        return [slide_data]
    # Seconde vague (Camille, 07/12) : les Sources ne se coupaient jamais et
    # tombaient à 14 pt, dernière ligne sous le bas de la diapositive. Elles se
    # coupent comme le reste quand rien ne tient à 16 pt ; le compte annoncé
    # est celui du fichier (compté par `_generate_document`).
    points = slide_data.get("points", [])
    if _geometrie(slide_data)["taille_corps"] is not None or len(points) < 2:
        return [slide_data]
    milieu = math.ceil(len(points) / 2)
    # Quatrième vague : une partie qui regroupe ses sous-titres se coupe entre
    # deux sous-titres, le plus près du milieu, jamais sous un sous-titre seul.
    coupes = [rang for rang, point in enumerate(points) if rang and _ligne_de_sous_titre(point)]
    if coupes:
        milieu = min(coupes, key=lambda rang: abs(rang - milieu))
    # Cinquième vague (Karim, Mistral, 08/12) : « Sources : » restait seul en
    # bas de la diapositive 4, ses liens sur la 5. Un libellé qui introduit
    # la suite passe avec ce qu'il introduit.
    while milieu > 1 and _libelle_d_introduction(points[milieu - 1]):
        milieu -= 1
    return [
        *_tenir_dans_les_diapositives({**slide_data, "points": points[:milieu]}),
        *_tenir_dans_les_diapositives({
            **slide_data, "title": _titre_de_suite(slide_data["title"]),
            "points": points[milieu:],
        }),
    ]


def _tableau_en_suites(slide_data: dict[str, Any], composition: Composition) -> list[dict[str, Any]]:
    """Un tableau trop long se poursuit sur la diapositive suivante, avec son
    en-tête ; les remarques restent sous la dernière partie."""
    entete, *corps = composition.tableau
    lots = [corps[i:i + MAX_LIGNES_DE_TABLEAU] for i in range(0, len(corps), MAX_LIGNES_DE_TABLEAU)]

    def ligne(cellules: list[str]) -> str:
        return "| " + " | ".join(cellules) + " |"

    return [
        {
            **slide_data, "title": slide_data["title"] if rang == 0 else _titre_de_suite(slide_data["title"]),
            "points": [ligne(entete), ligne(["---"] * len(entete)), *(ligne(c) for c in lot),
                       *(composition.notes if rang == len(lots) - 1 else [])],
        }
        for rang, lot in enumerate(lots)
    ]


# --- 0.93 : le nombre exact de diapositives demandé --------------------------------


_CONSIGNE_GRAPHIQUE_RE = re.compile(
    r"^\W*(?:direction artistique|consignes? (?:de|pour la) (?:mise en (?:forme|page)|style|design|présentation)|"
    r"charte graphique|style (?:visuel|graphique)|style|design|mise en page|format|notes? (?:de|pour la) (?:mise en page|design)|"
    r"présentation (?:de |en )?exactement)\b[^\n]*",
    re.IGNORECASE,
)
_MOT_D_ASPECT_RE = re.compile(r"\b(?:palette|couleurs?|fond|accents?|titres?|typographie|police|style|sobre|épuré|minimaliste|16:9|mise en page)\b")
_NOTE_VISUELLE_RE = re.compile(
    r"^\s*(?:[-*]\s+)?[\[(*_]*\s*(?:suggestion (?:visuelle|d'image|d’image)|accroche visuelle|visuels?|illustration|"
    r"image|photo|picto(?:gramme)?s?|icônes?|note (?:visuelle|de design|de mise en page)|mise en page|arrière-plan|fond)\s*"
    r"(?:suggérée?s?|proposée?s?|dorée?s?)?\s*[\])*_]*\s*:",
    re.IGNORECASE,
)
_CROCHETS_DE_DIAPO_RE = re.compile(rf"^\s*\[\s*(?P<t>{_PREFIXE_DIAPO}\b[^\]\n]*)\]\s*$", re.IGNORECASE | re.MULTILINE)


def _ligne_d_aspect(ligne: str) -> bool:
    """« Palette de couleurs : fond bleu nuit, titres dorés », où qu'elle soit."""
    trouve = re.match(
        r"^\W*(?:palette|couleurs?|style|design|charte graphique|direction artistique|thème|typographie)\b[^:\n]{0,24}:(?P<r>.+)$",
        ligne, re.IGNORECASE)
    return trouve is not None and len(set(_MOT_D_ASPECT_RE.findall(trouve.group("r").lower()))) >= 2


def _sans_consignes_graphiques(contenu: str) -> str:
    """Banc du 21/12 : les modèles écrivent leur direction artistique dans le
    contenu (« fond blanc, accents dorés… ») et la diapositive l'affichait. Le
    style est lu ailleurs ; ces notes ne sont pas pour le public. Seuls partent
    le préambule posé avant le premier titre et les lignes « Visuel : … »."""
    contenu = _CROCHETS_DE_DIAPO_RE.sub(lambda m: f"## {m.group('t').strip()}", contenu)
    lignes = contenu.split("\n")
    premier_titre = next((i for i, ligne in enumerate(lignes) if _titre_de_diapositive(ligne.strip())), 0)
    preambule = [ligne for ligne in lignes[:premier_titre] if ligne.strip()]
    if preambule and (_CONSIGNE_GRAPHIQUE_RE.match(preambule[0].strip())
                      or len(set(_MOT_D_ASPECT_RE.findall(" ".join(preambule).lower()))) >= 3):
        lignes = lignes[premier_titre:]
    return "\n".join(
        "\n---\n" if est_un_saut_de_page(ligne) else ligne
        for ligne in lignes if not _NOTE_VISUELLE_RE.match(ligne) and not _ligne_d_aspect(ligne)
    )


_NOTE_D_ORATEUR_RE = re.compile(
    r"^\s*(?:[-*]\s+)?(?:\*\*|_)?(?:\[Notes?\]|Notes?\s+(?:du|de\s+la|de\s+l['’])\s*(?:présentat\w+|orat\w+|intervenante?)\s*:)"
    r"(?:\*\*|_)?\s*:?\s*(?P<texte>.*)$", re.IGNORECASE)


def _separer_les_notes(contenu: str) -> tuple[str, dict[str, str]]:
    """« [Notes] Remercier Mme Roche » est pour la personne qui parle : ses notes, jamais la
    diapositive projetée. Rend le contenu sans elles, et les notes par titre de diapositive."""
    gardees: list[str] = []
    notes: dict[str, list[str]] = {}
    titre, dedans = "", False
    for ligne in contenu.split("\n"):
        lu = _titre_de_diapositive(ligne.strip())
        if lu is not None:
            titre = lu
        if trouvee := _NOTE_D_ORATEUR_RE.match(ligne):
            dedans = True
            notes.setdefault(_cle_de_titre(titre), []).append(trouvee["texte"].strip())
            continue
        dedans = dedans and bool(ligne.strip()) and lu is None and not re.match(r"\s*(?:-{3,}|\||[-*•]\s)", ligne)
        if dedans:
            notes[_cle_de_titre(titre)].append(ligne.strip())
        else:
            gardees.append(ligne)
    return "\n".join(gardees), {t: "\n".join(x for x in lignes if x) for t, lignes in notes.items()}


def _blocs(contenu: str) -> list[str]:
    return [b.strip() for b in re.split(r"\n[ \t]*-{3,}[ \t]*(?=\n|$)", "\n" + contenu) if b.strip()]


def _lire_par_blocs(contenu: str) -> list[dict[str, Any]]:
    """Un bloc entre deux « --- » est une diapositive, quels que soient les
    titres qu'il contient : « # 9 € » puis « **Panier moyen** » est un grand
    chiffre, pas une diapositive de plus (Kimi, 16 pour 8)."""
    slides: list[dict[str, Any]] = []
    for bloc in _blocs(contenu):
        titre, points = "", []
        for ligne in (brute.strip() for brute in bloc.split("\n")):
            if not ligne:
                continue
            lu = _titre_de_diapositive(ligne)
            if lu is not None and not titre and not est_un_chiffre(lu):
                titre = lu
            elif lu is not None:
                points.append(ChiffreEnTitre(f"**{lu}**") if ligne.startswith("#") and est_un_chiffre(lu) else f"**{lu}**")
            elif ligne.startswith(("- ", "* ")):
                points.append(ligne[2:].strip().removeprefix("> "))
            elif numerote := re.match(r"^(\d{1,2})[.)]\s+(.+)", ligne):
                points.append(PointNumerote(numerote.group(2).strip(), int(numerote.group(1))))
            else:
                points.append(ligne.removeprefix("> "))
        slides.extend(_en_lots(titre, points))
    return slides


def _reunir(premiere: dict[str, Any], seconde: dict[str, Any]) -> dict[str, Any]:
    suite = _cle_de_titre(seconde["title"]) in ("", _cle_de_titre(premiere["title"]), _cle_de_titre(_titre_de_suite(premiere["title"])))
    entre = [] if suite else [f"**{seconde['title']}**"]
    return {**premiere, "points": [*premiere["points"], *entre, *seconde["points"]]}


def _ajuster_au_nombre(slides: list[dict[str, Any]], cible: int) -> list[dict[str, Any]]:
    """Exactement `cible` diapositives de contenu : les deux voisines les plus
    légères se réunissent, la plus chargée se coupe. Aucun point n'est perdu."""
    slides = list(slides)

    def poids(slide: dict[str, Any]) -> float:
        genre = composer(slide["title"], slide["points"]).genre
        lourd = 900.0 if genre in ("graphique", "tableau") or _TITRE_SOURCES_RE.match(slide["title"]) else 0.0
        return lourd + sum(40 + len(p) for p in slide["points"])

    while len(slides) > max(1, cible):
        rang = min(range(len(slides) - 1), key=lambda i: poids(slides[i]) + poids(slides[i + 1]))
        slides[rang:rang + 2] = [_reunir(slides[rang], slides[rang + 1])]
    while len(slides) < cible:
        candidats = [i for i, s in enumerate(slides) if len(s["points"]) >= 2
                     and not graphiques_annonces("\n".join(s["points"])) and not _TITRE_SOURCES_RE.match(s["title"])
                     and composer(s["title"], s["points"]).genre not in ("graphique", "tableau")]
        if not candidats:
            break
        rang = max(candidats, key=lambda i: poids(slides[i]))
        slide = slides[rang]
        points = slide["points"]
        coupes = [i for i, p in enumerate(points) if i and _ligne_de_sous_titre(p)]
        milieu = min(coupes, key=lambda i: abs(i - len(points) / 2)) if coupes else math.ceil(len(points) / 2)
        titre = _titre_de_suite(slide["title"])
        reste = points[milieu:]
        if coupes and len(reste) > 1:
            titre, reste = re.sub(r"^\*\*|\*\*$", "", reste[0]).strip(), reste[1:]
        slides[rang:rang + 1] = [{**slide, "points": points[:milieu]}, {**slide, "title": titre, "points": reste}]
    return slides


def _couverture_ecrite(blocs: list[str], slides: list[dict[str, Any]]) -> tuple[str, str | None] | None:
    """Le premier bloc est la couverture quand il n'a qu'un titre et une à
    trois lignes courtes, sans puce, avant d'autres blocs. Sous un titre
    différent de celui du fichier, il sortait en diapositive 2, juste après
    une couverture vide (Kimi et Qwen, banc du 21/12)."""
    lignes = [ligne.strip() for ligne in blocs[0].split("\n") if ligne.strip()] if blocs else []
    # Un bloc sans titre rejoint la diapositive d'avant : les deux comptes diffèrent, la première reste la première.
    seule = bool(lignes) and len(slides[0]["points"]) == len(lignes) - 1 and _titre_de_diapositive(lignes[0]) == slides[0]["title"]
    if len(blocs) < 3 or (len(blocs) != len(slides) and not seule):
        return None
    if not re.match(r"^#{1,2}\s+\S", lignes[0]) or _TITRE_DE_COUVERTURE_RE.match(slides[0]["title"]):
        return None
    suite = lignes[1:]
    if not 1 <= len(suite) <= 3 or any(
            re.match(r"^(?:[-*]\s|\d+[.)]\s|\||#{1,6}\s|>)", ligne) or len(ligne) > 90 or "://" in ligne or est_un_chiffre(ligne)
            for ligne in suite):
        return None
    return slides[0]["title"], "\n".join(_sans_italique(ligne) for ligne in suite)


def lire_le_plan(
    contenu: str, titre_demande: str | None, nombre: int | None = None
) -> tuple[str, str | None, list[dict[str, Any]]]:
    """(titre, sous-titre, diapositives de contenu) d'un contenu Markdown.

    `nombre` : le compte exact demandé, couverture comprise. Il décide de la
    lecture par blocs ; l'ajustement final vient après (`_ajuster_au_nombre`)."""
    contenu = _sans_consignes_graphiques(contenu)
    blocs = _blocs(contenu)
    slides = _lire_par_blocs(contenu) if nombre and len(blocs) == nombre else _diapositives_de(contenu)
    if not slides:
        return titre_demande or "Présentation", None, []
    if len(slides) > 2 and not slides[0]["points"] and _TITRE_DE_COUVERTURE_RE.match(slides[1]["title"]):
        # « # Carte de fidélité » puis « ## Diapositive 1 — Page de titre ».
        slides = [{**slides[1], "title": slides[0]["title"]}, *slides[2:]]
    if couverture := _couverture_ecrite(blocs, slides):
        return couverture[0], couverture[1], slides[1:]
    titre, sous_titre, corps = _separer_titre(slides, titre_demande)
    if nombre and len(slides) == nombre == len(corps):
        # Le modèle a écrit le compte exact : sa première diapositive est la
        # couverture, même avec cinq lignes sous son titre.
        premiere = corps[0]
        lignes = [_sans_italique(p) for p in premiere["points"]]
        if premiere["title"] and _tient_en_couverture(premiere["title"], lignes):
            return premiere["title"], "\n".join(lignes) or None, corps[1:]
    return titre, sous_titre, corps


def diapositives_annoncees(contenu: str) -> int | None:
    """Combien de diapositives le modèle a écrites, quand son texte le dit sans ambiguïté : des blocs entre « --- », un seul
    titre chacun. C'est aussi le nombre qu'il annonce : cinq annoncées, six rendues, parce qu'une ligne en gras sous le premier
    titre ouvrait une diapositive de plus (0.93, passe 9)."""
    blocs = _blocs(_sans_consignes_graphiques(contenu))
    un_titre = all(len(re.findall(r"(?m)^#{1,6}\s+\S", bloc)) == 1 for bloc in blocs)
    return len(blocs) if len(blocs) >= 3 and un_titre else None


def nombre_de_diapositives_ecrites(contenu: str, titre: str | None, nombre: int) -> int:
    """Ce que le contenu donnera, couverture comprise, avant tout ajustement."""
    _, _, slides = lire_le_plan(contenu, titre, nombre)
    return 1 + len(slides)


class PptxSkill(CodeGenSkill):
    """
    Skill de génération de présentations PowerPoint.

    Crée des présentations .pptx professionnelles avec le style Synoptia dark.
    Approche code-execution : le LLM génère du code python-pptx.
    Fallback automatique vers l'ancien parser Markdown.
    """

    skill_id = "pptx-pro"
    name = "Présentation PowerPoint"
    description = "Génère une présentation PowerPoint avec le style Synoptia"
    output_format = FileFormat.PPTX

    def __init__(self, output_dir: Path):
        super().__init__(output_dir)

    def get_system_prompt_addition(self) -> str:
        """Consigne de la voie code (0.93) : la même que dans une conversation.
        Les couleurs viennent de la demande, plus de ce texte."""
        return PROMPTS["pptx"]

    def get_markdown_prompt_addition(self) -> str:
        """Instructions Markdown pour modèles non code-capable."""
        return """
## Instructions pour génération de présentation PowerPoint

Génère le contenu de la présentation, slide par slide.
Sépare chaque slide par --- (trois tirets sur une ligne seule).
Chaque slide commence par ## Titre de la slide, suivi de 3-5 points clés.
Le titre seul, sans préfixe « Diapo 2 — » ni « Slide 3 : ».
Reprends TOUT le contenu déjà montré à l'utilisateur dans la conversation : une slide par titre, aucun résumé.

### Structure attendue
1. Slide titre : ## Titre de la présentation (+ sous-titre en italique), une seule fois
2. Slides de contenu : ## Titre + liste de points clés (- point)
3. Pas de slide « Merci » : le nombre de slides est celui annoncé à l'utilisateur

### Exemple de format
## Introduction au sujet
- Premier point important
- Deuxième point avec **élément clé**
- Troisième point

---

## Analyse détaillée
- Point d'analyse 1
- Point d'analyse 2

NE génère PAS de code Python. Écris directement le contenu textuel des slides.
""" + GUIDE_POWERPOINT

    def controler_livrable(self, chemin: Path, *, du_code: bool) -> list[str]:
        """0.91 : le préfixe « Slide 2 — » laissé par le code est retiré.

        Le repli ne le pose plus (`_titre_de_diapositive`) ; le chemin code
        (macOS et Windows) écrit ses titres lui-même. python-pptx réenregistre
        sans rien perdre (images et graphiques gardés), contrairement à
        openpyxl pour le classeur.
        """
        if not du_code:
            return []
        prs = Presentation(str(chemin))
        modifie = logo_powerpoint(prs)
        for slide in prs.slides:
            for forme in slide.shapes:
                if forme.has_text_frame and _retirer_prefixe_du_paragraphe(
                    forme.text_frame.paragraphs[0]
                ):
                    modifie = True
        if modifie:
            prs.save(str(chemin))
        return []

    def avertissement_du_livrable(
        self, chemin: Path, params: SkillParams, *, code: str | None, constats: list[str]
    ) -> str | None:
        """0.93 : le nombre de diapositives et les graphiques demandés que le
        fichier n'a pas, en mots de la personne."""
        prs = Presentation(str(chemin))
        avis = []
        nombre, obtenu = params.metadata.get("_nb_diapositives"), len(prs.slides)
        if isinstance(nombre, int) and nombre != obtenu:
            avis.append(f"tu as demandé {nombre} diapositives, ce fichier en compte {obtenu}")
        if code is None:
            poses = sum(bool(forme.has_chart) for slide in prs.slides for forme in slide.shapes)
            manquants = graphiques_annonces(params.content) - poses
            if manquants > 0:
                avis.append(
                    "un graphique prévu n'a pas été posé, faute de chiffres à tracer" if manquants == 1
                    else f"{manquants} graphiques prévus n'ont pas été posés, faute de chiffres à tracer")
        texte = " ; ".join(avis)
        return texte[:1].upper() + texte[1:] + "." if texte else None

    async def _fallback_execute(
        self, params: SkillParams, file_id: str, output_path: Path
    ) -> SkillResult:
        """
        Fallback : ancien parser Markdown -> python-pptx.

        Args:
            params: Paramètres de génération
            file_id: ID du fichier pré-généré
            output_path: Chemin de sortie pré-calculé

        Returns:
            Résultat avec chemin vers le fichier généré
        """
        # Créer la présentation
        prs = Presentation()
        prs.slide_width = Inches(13.333)  # 16:9
        prs.slide_height = Inches(7.5)
        palette = palette_des_diapositives(params.metadata.get("_style_demande"))
        _theme_du_fichier(prs, palette)
        preparer_les_modeles(prs, palette)

        nombre = params.metadata.get("_nb_diapositives")
        nombre = nombre if isinstance(nombre, int) and nombre >= 2 else None
        # 0.91 : la première diapositive du modèle n'est plus doublée, son
        # sous-titre n'est plus une puce.
        contenu, notes = _separer_les_notes(params.content)
        titre, sous_titre, slides_content = lire_le_plan(contenu, params.title, nombre or diapositives_annoncees(contenu))
        if not slides_content:
            # Revue 30/08 : sans slides Markdown, le repli collait le Python
            # (TRIANGLE) ou ne livrait que Titre + Merci.
            raise LivrableInexploitable(
                "le contenu produit n'est pas exploitable (aucune diapositive de contenu)"
            )
        if nombre:
            slides_content = _ajuster_au_nombre(slides_content, nombre - 1)
        self._add_title_slide(prs, titre, sous_titre, palette)

        # Slides de contenu
        commune = _taille_commune_des_titres([s["title"] or titre for s in slides_content])
        hauteurs = [m[1] for s in slides_content if (m := _mise_en_page_du_titre(s["title"] or titre, commune))[0] >= 26]
        for slide_data in slides_content:
            slide_data = {**slide_data, "title": slide_data["title"] or titre, "taille_titre": commune,
                          "hauteur_titre": max(hauteurs, default=0) if commune < 36 else 0}
            for morceau in _tenir_dans_les_diapositives(slide_data, exact=nombre is not None):
                self._add_content_slide(prs, morceau, palette, exact=nombre is not None)

        for diapositive in prs.slides if notes else ():
            affiche = next((f.text_frame.text for f in diapositive.shapes if f.has_text_frame and f.text_frame.text.strip()), "")
            if dite := notes.pop(_cle_de_titre(affiche), ""):
                diapositive.notes_slide.notes_text_frame.text = dite

        if (style := params.metadata.get("_style_demande") or {}).get("mots"):
            for forme in [forme for diapositive in prs.slides for forme in diapositive.shapes]:
                cadres = [c.text_frame for ligne in forme.table.rows for c in ligne.cells] if forme.has_table else (
                    [forme.text_frame] if forme.has_text_frame else [])
                for paragraphe in [p for cadre in cadres for p in cadre.paragraphs]:
                    colorer_les_passages(paragraphe, style, palette.fond, _encrer)

        # Sauvegarder
        logo_powerpoint(prs)
        prs.save(str(output_path))

        # Calculer la taille
        file_size = output_path.stat().st_size

        logger.info(f"Generated PPTX (fallback): {output_path} ({file_size} bytes)")

        return SkillResult(
            file_id=file_id,
            file_path=output_path,
            file_name=output_path.name,
            file_size=file_size,
            mime_type=self.get_mime_type(),
            format=self.output_format,
        )

    def _parse_content(self, content: str) -> list[dict[str, Any]]:
        """
        Parse le contenu en structure de slides.

        Args:
            content: Contenu généré par le LLM

        Returns:
            Liste de dictionnaires avec titre et points pour chaque slide
        """
        slides: list[dict[str, Any]] = []

        # Découper par délimiteurs --- ou par titres #
        blocks = re.split(r'\n---\n|\n-{3,}\n', content)
        # Seconde vague (Synthetic, banc du 07/12) : sans `---`, « # titre »,
        # « ## sous-titre », puis des sections en « # » : le « ## » est le
        # sous-titre, au même titre que dans un contenu découpé en `---`.
        niveaux = [len(m.group(1)) for m in re.finditer(r"^\s*(#{1,3})\s", content, re.M)]
        sous_titre_en_diese = len(niveaux) > 2 and niveaux[:3] == [1, 2, 1]
        # Sixième vague (Karim, Kimi, 08/12) : « # Décarbonation… » puis
        # « **KB Conseil — 8 décembre 2026** » et deux lignes, sans `---`, les
        # diapositives en « ## N. … » : la ligne en gras devenait la
        # diapositive 2. Quand les diapositives s'écrivent en « # », une ligne
        # courte en gras posée sous le titre de couverture en est le sous-titre.
        diapositives_en_diese = len(niveaux) > 1
        titre_numerote = False

        for block in blocks:
            block = block.strip()
            if not block:
                continue

            lines = block.split('\n')
            sans_titre = not any(_titre_de_diapositive(x.strip()) for x in lines)
            if sans_titre and not slides:
                # Une couverture sans dièse garde ses lignes ; « Voici la présentation : » n'en est pas une.
                premiere, *suite = [x.strip() for x in lines if x.strip()]
                if len(blocks) > 1 and len(premiere) <= 80 and not _ANNONCE_RE.search(premiere) and not re.match(r"[-*|>]|\d+[.)]\s", premiere):
                    lines = [f"# {premiere}", *suite]
                    sans_titre = False
            title = None
            niveau_du_titre = 0
            # Quatrième vague (Karim, 08/12) : niveau du titre de partie dont
            # les sous-titres s'écrivent dans le corps, None hors d'une partie.
            niveau_de_partie: int | None = None
            points: list[str] = []

            for line in lines:
                line = line.strip()
                if not line:
                    continue

                # Titre de slide. B-1457 : un modèle local écrit ses titres en
                # gras (« **Contexte** ») ou en `###` ; chaque titre ouvre sa
                # diapositive, même sans séparateur `---`.
                titre_lu = _titre_de_diapositive(line)
                if line.startswith("> "):
                    line = line[2:].strip()
                if titre_lu is not None and title and not points and not slides and (
                        len(blocks) > 1 or sous_titre_en_diese
                        or (diapositives_en_diese and 1 <= niveau_du_titre <= 2
                            and _ligne_de_couverture_en_gras(line))):
                    # Synthetic (essai du 07/12) : « # Titre » puis « ## Sous-titre »
                    # dans le premier bloc d'un contenu découpé en `---` : le
                    # sous-titre de la couverture, pas une diapositive de plus.
                    points.append(titre_lu)
                elif (
                    titre_lu is not None
                    and title
                    and not points
                    and (niveau_du_titre >= 2 or (niveau_du_titre == 1 and slides))
                    and _plus_profond(line, niveau_du_titre)
                ):
                    # Karim (Synthetic, 08/12) : « ## 6. Calendrier 2026 » puis
                    # « ### Séquence indicative… » donnait une diapositive au
                    # titre seul, sans corps. Le sous-titre ouvre le corps.
                    # Quatrième vague (Karim, Kimi et Mistral) : la partie
                    # s'écrit aussi en « # » (« # 1. L'essentiel », « # Diapositive 8 »),
                    # et ses sous-titres suivants restent dans son corps. La
                    # couverture (premier titre « # ») n'est pas concernée.
                    points.append(f"**{titre_lu}**")
                    niveau_de_partie = niveau_du_titre
                elif (
                    titre_lu is not None
                    and niveau_de_partie is not None
                    and _plus_profond(line, niveau_de_partie)
                ):
                    points.append(f"**{titre_lu}**")
                elif (
                    titre_lu is not None
                    and title
                    and points
                    and titre_numerote
                    and niveau_du_titre >= 1
                    and _plus_profond(line, niveau_du_titre)
                    and not _ligne_numerotee(line)
                    and not _TITRE_SOURCES_RE.match(titre_lu)
                ):
                    # Sixième vague (Karim, Kimi, 08/12) : « ## 5. France 2030 »,
                    # une ligne, puis « Dossier à préparer sans attendre » et
                    # « Vérifications préalables », sous-titres sans numéro :
                    # deux diapositives de plus (11 pour 8). Les mêmes
                    # sous-titres placés en tête de la diapositive 4 restaient
                    # dans son corps. Sous un titre numéroté, un sous-titre plus
                    # profond et sans numéro reste dans le corps, où qu'il soit.
                    points.append(f"**{titre_lu}**")
                    niveau_de_partie = niveau_du_titre
                elif titre_lu is not None:
                    if title or points:
                        slides.extend(_avec_niveau(
                            _en_lots(self._titre_ou_suite(title, slides), points),
                            niveau_du_titre if title else None))
                        points = []
                    title = titre_lu
                    niveau_du_titre = _niveau_de_titre(line)
                    titre_numerote = _ligne_numerotee(line)
                    niveau_de_partie = None
                # Points
                elif line.startswith('- ') or line.startswith('* '):
                    points.append(line[2:].strip().removeprefix("> "))
                elif numerote := re.match(r'^(\d+)\.\s', line):
                    # 0.93 : le point garde son rang (étapes numérotées).
                    points.append(PointNumerote(line[numerote.end():].strip(), int(numerote.group(1))))
                # Texte normal. 0.94 : après « --- », un paragraphe ou un tableau sans titre disparaissait de la présentation.
                elif title or (sans_titre and slides):
                    points.append(line)

            if sans_titre and points and slides and not slides[-1]["points"]:
                # « ## Nos tarifs », « --- », puis les tarifs : une seule diapositive.
                slides[-1:] = _avec_niveau(_en_lots(slides[-1]["title"], points), slides[-1].get("niveau"))
            elif title or points:
                # 0.91 : ni « Slide » ni puces jetées au-delà de six.
                slides.extend(_avec_niveau(
                    _en_lots(self._titre_ou_suite(title, slides), points),
                    niveau_du_titre if title else None))

        slides = _rattacher_les_titres_de_partie(slides)
        for slide in slides:
            slide.pop("niveau", None)
        return self._ecraser_cycle_repete(self._retirer_cloture_du_modele(slides))

    @staticmethod
    def _titre_ou_suite(title: str | None, slides: list[dict[str, Any]]) -> str:
        """Un bloc sans titre continue la diapositive d'avant ; le tout
        premier reste sans titre (le générateur pose alors le titre demandé).
        Le libellé anglais « Slide » ne sort plus jamais."""
        if title:
            return title
        return _titre_de_suite(slides[-1]["title"]) if slides else ""

    def _retirer_cloture_du_modele(
        self, slides: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Retire la diapositive de fin écrite par le modèle.

        31/08 : le générateur pose TOUJOURS sa propre clôture. Quand le
        modèle écrivait aussi `## Merci`, le PPTX sortait avec deux
        « Merci », dont une vide (constaté sur la présentation dauphins).
        On ne retire que la dernière, et seulement si elle n'a aucun point :
        une diapositive « Merci » qui porte du contenu reste du contenu.
        """
        while slides and not slides[-1]["points"] and re.match(
            r"^(merci|remerciements|thank you)\b",
            slides[-1]["title"].strip(),
            re.I,
        ):
            slides = slides[:-1]
        return slides

    def _ecraser_cycle_repete(
        self, slides: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Si P1-P2-P3 se répète, on ne garde qu'un tour (constat 30/08)."""
        n = len(slides)
        if n < 4:
            return slides
        for k in range(2, n // 2 + 1):
            tours = n // k
            if tours < 2:
                continue
            cycle = slides[:k]
            if len({s["title"] for s in cycle}) < 2:
                continue
            ok = True
            for i, slide in enumerate(slides):
                ref = cycle[i % k]
                if i >= tours * k + (n % k):
                    break
                if slide["title"] != ref["title"] or slide["points"] != ref["points"]:
                    ok = False
                    break
            if ok and cycle * tours + cycle[: n % k] == slides:
                return cycle
        return slides

    def _nouvelle_diapositive(self, prs: Any, palette: Palette, modele: int = 5) -> tuple[Any, Any]:
        """Une diapositive « Titre seul » (ou de couverture) : son titre est un
        vrai titre, lu par le plan de PowerPoint et par les lecteurs d'écran."""
        slide = prs.slides.add_slide(prs.slide_layouts[modele])
        self._set_background(slide, couleur(palette.fond))
        cadre = slide.shapes.title.text_frame
        cadre.word_wrap = True
        cadre.auto_size = MSO_AUTO_SIZE.NONE
        cadre.vertical_anchor = MSO_ANCHOR.TOP
        return slide, slide.shapes.title

    def _add_title_slide(
        self, prs: Any, title: str, sous_titre: str | None = None, palette: Palette = PALETTE_PAR_DEFAUT
    ) -> None:
        """Ajoute la slide de titre."""
        slide, titre = self._nouvelle_diapositive(prs, palette, modele=0)

        # Titre centré (seconde vague : taille et place calculées, sans chevauchement)
        mise = _mise_en_page_de_couverture(title, sous_titre)
        titre.left, titre.top = Inches(0.5), Inches(mise["haut_titre"])
        titre.width, titre.height = Inches(12.333), Inches(mise["hauteur_titre"])
        paragraphe = titre.text_frame.paragraphs[0]
        ecrire_texte_formate(paragraphe, title, lien=palette.accent_texte)
        paragraphe.font.name = palette.police_titre
        paragraphe.font.size = Pt(mise["taille_titre"])
        paragraphe.font.bold = True
        paragraphe.font.color.rgb = couleur(palette.titre)
        paragraphe.alignment = PP_ALIGN.CENTER

        # B-1453 : plus de sous-titre « Synoptia - L'entrepreneur augmenté » :
        # la présentation est celle de l'utilisatrice, pas de l'éditeur.
        # 0.91 : le sous-titre écrit par le modèle, s'il y en a un.
        boite = slide.placeholders[1]
        if sous_titre:
            boite.left, boite.top = Inches(0.5), Inches(mise["haut_sous_titre"])
            boite.width, boite.height = Inches(12.333), Inches(mise["hauteur_sous_titre"])
            cadre = boite.text_frame
            cadre.word_wrap = True
            cadre.auto_size = MSO_AUTO_SIZE.NONE
            cadre.vertical_anchor = MSO_ANCHOR.TOP
            for rang, ligne in enumerate(sous_titre.split("\n")):
                taille = mise["taille_sous_titre"] if rang == 0 else mise["taille_sous_titre_suite"]
                for indice, partie in enumerate(_lignes_de_liens(ligne, taille)):
                    paragraphe = cadre.add_paragraph() if rang or indice else cadre.paragraphs[0]
                    ecrire_texte_formate(paragraphe, partie, lien=palette.accent_texte)
                    paragraphe.font.name = palette.police_corps
                    paragraphe.font.size = Pt(taille)
                    paragraphe.font.color.rgb = couleur(palette.doux)
                    paragraphe.space_before = Pt(0)
                    # LibreOffice décale hors page un lien centré sur plusieurs lignes.
                    # Quand un seul libellé est trop long, il repart de la marge gauche.
                    lien_long = _lignes(paragraphe.text, taille, 0.55) > 1 and any(
                        run.hyperlink.address for run in paragraphe.runs
                    )
                    paragraphe.alignment = PP_ALIGN.LEFT if lien_long else PP_ALIGN.CENTER
        else:
            boite._element.getparent().remove(boite._element)

        # 0.91 (personas du 07/12) : plus de diapositive « Merci » ajoutée
        # d'office, elle faussait le nombre annoncé ; la mention reste ici.
        toile = Toile(slide, palette)
        toile.texte(0.5, 6.7, 12.333, 0.35, "Rédigé avec l’IA de THÉRÈSE", 12, teinte=palette.doux, aligne="c")
        toile.trait(5.967, mise["haut_titre"] + mise["hauteur_titre"] + 0.14, 1.4)

    def _add_content_slide(
        self, prs: Any, slide_data: dict[str, Any], palette: Palette = PALETTE_PAR_DEFAUT, exact: bool = False
    ) -> None:
        """Ajoute une slide de contenu."""
        slide, titre = self._nouvelle_diapositive(prs, palette)
        toile = Toile(slide, palette)
        # 0.93 : chiffres clés, tableau, graphique, étapes, cartes, phrase ou
        # citation quand les points en sont ; sinon la liste.
        points = slide_data.get("points", [])
        composition = composer(slide_data["title"], points)
        geometrie = (_geometrie(slide_data, exact) if composition.genre == "liste"
                     else _geometrie_du_corps(slide_data, exact, float(slide_data.get("hauteur_titre") or 0)))

        # Titre (0.91 : boîte à la hauteur du titre, retour à la ligne)
        titre.text_frame.margin_left = titre.text_frame.margin_right = 0
        titre.left, titre.top = Inches(0.75), Inches(_HAUT_DU_TITRE_IN)
        titre.width, titre.height = Inches(11.833), Inches(geometrie["hauteur_titre"])
        # Le titre se pose sur son trait, même s'il tient sur moins de lignes que prévu.
        titre.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
        paragraphe = titre.text_frame.paragraphs[0]
        ecrire_texte_formate(paragraphe, slide_data["title"], lien=palette.accent_texte)
        paragraphe.font.name = palette.police_titre
        paragraphe.font.size = Pt(geometrie["taille_titre"])
        paragraphe.font.bold = True
        paragraphe.font.color.rgb = couleur(palette.titre)
        paragraphe.alignment = PP_ALIGN.LEFT

        # Barre accent sous le titre (0.91 : sous la boîte, jamais dedans)
        toile.bloc(0.75, geometrie["haut_trait"], 1.1, 0.05, palette.accent)

        if not dessiner(toile, composition, geometrie["haut_corps"]):
            self._ajouter_la_liste(slide, composition.notes, geometrie, palette)

    def _ajouter_la_liste(self, slide: Any, points: list[str], geometrie: dict[str, Any], palette: Palette) -> None:
        # Points (0.91 : taille calculée pour tenir dans la boîte. Pas de
        # consigne d'ajustement automatique : LibreOffice la rejoue en plus
        # et réduit le texte bien au-delà du nécessaire, vu au rendu.)
        taille = geometrie["taille_corps"] or _TAILLE_MINIMUM_DU_CORPS
        # Sixième vague : la diapositive des Sources trop longue pour 14 pt
        # passe en deux colonnes plutôt qu'en corps minuscule.
        if geometrie["colonnes"] == 2:
            largeur = (11.833 - _ECART_DES_COLONNES_IN) / 2
            colonnes = [
                (0.75, points[:geometrie["coupe"]]),
                (0.75 + largeur + _ECART_DES_COLONNES_IN, points[geometrie["coupe"]:]),
            ]
        else:
            largeur, colonnes = 11.833, [(0.75, points)]

        for gauche, morceau in colonnes:
            content_box = slide.shapes.add_textbox(
                Inches(gauche), Inches(geometrie["haut_corps"]), Inches(largeur),
                Inches(geometrie["hauteur_corps"]),
            )
            content_frame = content_box.text_frame
            content_frame.word_wrap = True
            content_frame.auto_size = MSO_AUTO_SIZE.NONE

            for i, point in enumerate(morceau):
                p = content_frame.paragraphs[0] if i == 0 else content_frame.add_paragraph()
                # Un sous-titre annonce quelque chose : une ligne en gras que rien
                # ne suit est un point comme les autres, avec sa puce.
                sous_titre = (_ligne_de_sous_titre(point) and i + 1 < len(morceau)
                              and not _ligne_de_sous_titre(morceau[i + 1]))
                corps = _taille_du_point(point, taille, geometrie["serre"], geometrie["sources"])
                ecrire_texte_formate(p, point, adresses_nues=True, lien=palette.accent_texte)
                p.font.name = "Arial"
                if palette.police_corps != POLICE_DES_DIAPOSITIVES:
                    p.font.name = palette.police_corps
                p.font.size = Pt(corps)
                p.font.color.rgb = couleur(palette.texte)
                p.space_before = Pt(geometrie["espace_avant"])
                p.level = 0
                if sous_titre:
                    # Une refonte distingue la couleur des titres de celle des ornements.
                    for run in p.runs:
                        run.font.color.rgb = couleur(palette.titre if palette.titres_uniformes else palette.accent_texte)
                elif len(points) > 1 and not _libelle_d_introduction(point):
                    poser_puce(p, min(corps, 20), palette.accent)

    def _set_background(self, slide, color: RGBColor) -> None:
        """Définit la couleur de fond d'une slide."""
        background = slide.background
        fill = background.fill
        fill.solid()
        fill.fore_color.rgb = color


def _encrer(run: Any, teinte: str) -> None:
    run.font.color.rgb = couleur(teinte)


# --- 0.91 : le fichier part du plan que l'utilisateur a vu -------------------

# « au moins 8 diapositives » n'est pas une version courte : seuls ces
# mots-là retiennent le contenu passé tel quel.
_DEMANDE_DE_RESUME_RE = re.compile(
    r"\b(?:courte?|plus court|résum|resum|synth|en moins de|moins long|rédui|redui"
    r"|allég|alleg|condens|une (?:seule )?diapo|1 diapo)",
    re.IGNORECASE,
)
#: « Enlève la diapo 3 » : un plan plus court est alors le bon.
_DEMANDE_DE_RETRAIT_RE = re.compile(
    r"\b(?:enl[eè]v|supprim|retir|efface|ôte|vire(?:r|z)?\b|fusionn|regroup)|\bsans\s+(?:la|le|les)\b", re.IGNORECASE
)
_SANS_LES_SOURCES_RE = re.compile(
    r"\b(?:enl[eè]v|supprim|retir|efface|ôte|vire(?:r|z)?\b|sans\b|pas de\b)[^.;\n]{0,40}\b(?:sources|liens)\b", re.IGNORECASE
)
_NOMBRE_ECRIT_RE = re.compile(r"\d+(?:[\s\u00a0\u202f.,]\d+)*")
#: Début d'un reçu tel que le modèle le relit (`routers/chat.py`,
#: `_contenu_rejoue`) : le fichier déjà créé, pas un plan montré à la personne.
_DEBUT_D_UN_RECU = "[Trace du logiciel, pas une réponse rédigée"
_MOT_SIGNIFIANT_RE = re.compile(r"[^\W\d_]{5,}", re.UNICODE)


def _diapositives_de(texte: str) -> list[dict[str, Any]]:
    """Le découpage du repli, sans instance de skill ni dossier de sortie."""
    return PptxSkill.__new__(PptxSkill)._parse_content(texte)


def _volume(slides: list[dict[str, Any]]) -> int:
    return sum(len(slide["title"]) + sum(len(p) for p in slide["points"]) for slide in slides)


def _mots(texte: str) -> set[str]:
    return {mot.casefold() for mot in _MOT_SIGNIFIANT_RE.findall(texte)}


def _nombres(texte: str) -> set[str]:
    return {re.sub(r"\D", "", nombre) for nombre in _NOMBRE_ECRIT_RE.findall(texte)}


def _corrige_le_plan(demande: str, contenu: str, plan: str, diapositives: int) -> bool:
    """La demande change le plan vu, et le contenu passé en tient compte : une
    diapositive retirée, le nombre demandé, un chiffre donné dans ce message."""
    if _DEMANDE_DE_RETRAIT_RE.search(demande) or nombre_de_diapositives([demande]) == diapositives:
        return True
    return bool(_nombres(demande) & (_nombres(contenu) - _nombres(plan)))


def _sans_question_finale(texte: str) -> str:
    """« Veux-tu que je génère le fichier ? » n'est pas une puce du plan."""
    lignes = texte.rstrip().split("\n")
    while lignes and (
        not lignes[-1].strip()
        or (
            lignes[-1].strip().endswith("?")
            and _titre_de_diapositive(lignes[-1].strip()) is None
            and not re.match(r"^\s*(?:[-*]|\d+\.)\s", lignes[-1])
        )
    ):
        lignes.pop()
    return "\n".join(lignes)


def reprendre_plan_vu(
    arguments: dict[str, Any],
    texte_du_tour: str,
    messages_vus: list[str],
    demande: str,
) -> dict[str, Any]:
    """Point 17 undecies du plan 0.91 : construire le fichier depuis le plan vu.

    Cas de Ludo (06/12, Mistral) : le plan riche, diapositive par diapositive,
    était dans la conversation ; le modèle a ensuite appelé `generate_document`
    avec un contenu bien plus maigre, et le fichier en est sorti. Quand le
    dernier plan montré à l'utilisateur (texte de ce tour, puis réponses
    précédentes, la plus récente d'abord) porte plus de diapositives et plus
    de texte, sur le même sujet, c'est lui qui part dans le fichier. Rien ne
    change pour une version courte demandée, un autre sujet, un autre format
    ou du code python-pptx.

    0.93 : ni pour une retouche. Le reçu d'un fichier déjà créé, relu par le
    modèle avec son contenu, passait pour un plan montré : « enlève la diapo 3 »
    rendait l'ancienne présentation, la trace du logiciel sur sa couverture.
    """
    if str(arguments.get("format") or "").lower() != "pptx":
        return arguments
    contenu = str(arguments.get("content") or "")
    from app.services.skills.code_executor import contenu_ressemble_a_du_python

    if not contenu.strip() or contenu_ressemble_a_du_python(contenu):
        return arguments
    # Le modèle dit reprendre un fichier, ou en ôter une partie : son texte est la version voulue, quels que soient les mots de la demande (passe 9).
    dit = bool(arguments.get("a_retirer")) or arguments.get("reprise") in REPRISES
    plan = contenu if dit else _plan_le_plus_riche(contenu, texte_du_tour, messages_vus, demande)
    final = plan if _SANS_LES_SOURCES_RE.search(demande or "") else _avec_sources_vues(plan, [texte_du_tour, *messages_vus])
    if final == contenu:
        return arguments
    return {**arguments, "content": final}


def _plan_le_plus_riche(
    contenu: str, texte_du_tour: str, messages_vus: list[str], demande: str
) -> str:
    if _DEMANDE_DE_RESUME_RE.search(demande or ""):
        return contenu
    passe = _diapositives_de(contenu)
    mots_passes = _mots(contenu)
    for texte in [texte_du_tour, *messages_vus]:
        if not texte or not texte.strip():
            continue
        if texte.startswith(_DEBUT_D_UN_RECU):
            # Un fichier est déjà sorti de ce qui précède : la version que le
            # modèle vient d'écrire est la bonne.
            return contenu
        texte = retirer_notes_du_logiciel(texte)
        vu = _diapositives_de(texte)
        if len([s for s in vu if s["title"]]) < 3:
            continue
        # Le plan le plus récent décide seul : s'il n'est pas plus riche,
        # le contenu passé est le bon.
        if len(vu) <= len(passe) or _volume(vu) <= _volume(passe):
            return contenu
        if _corrige_le_plan(demande or "", contenu, texte, len(passe)):
            return contenu
        communs = mots_passes & _mots(texte)
        if not mots_passes or len(communs) < 0.5 * len(mots_passes):
            return contenu
        logger.info(
            "PowerPoint : plan vu repris (%d diapositives au lieu de %d)",
            len(vu), len(passe),
        )
        return _sans_question_finale(texte.strip())
    return contenu


_LIEN_MARKDOWN_RE = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
_URL_NUE_RE = re.compile(r"(?<![(\[/])\bhttps?://[^\s)\]>,;]+")
_LIGNE_SOURCES_RE = re.compile(r"^\s*(?:[-*]\s*)?(?:\*\*|__)?sources?(?:\*\*|__)?\s*:", re.IGNORECASE)
# 0.91 (essai Mistral du 07/12) : douze liens et les notes de vigilance
# débordaient en bas ; huit tiennent avec les notes, dans l'ordre où ils ont été montrés.
_SOURCES_PAR_DIAPOSITIVE_MAX = 8
_MARQUE_SOURCES = "\x00sources\x00"


def _sources_vues(textes: list[str]) -> list[str]:
    """Puces « [titre](url) » des liens que l'utilisateur a vus, dans l'ordre,
    sans doublon. Seuls les textes montrés comptent : aucune source inventée."""
    return [f"[{titre}]({url})" for titre, url in _liens_vus(textes)][:_SOURCES_PAR_DIAPOSITIVE_MAX]


def _liens_vus(textes: list[str]) -> list[tuple[str, str]]:
    """(titre, adresse) de tous les liens montrés, dans l'ordre, sans doublon."""
    liens: list[tuple[str, str]] = []
    vues: set[str] = set()
    for texte in textes:
        if not texte:
            continue
        trouvailles: list[tuple[int, str, str]] = [
            (m.start(), m.group(1).strip(), m.group(2).rstrip(".")) for m in _LIEN_MARKDOWN_RE.finditer(texte)
        ]
        sans_liens = _LIEN_MARKDOWN_RE.sub(lambda m: " " * len(m.group(0)), texte)
        for m in _URL_NUE_RE.finditer(sans_liens):
            url = m.group(0).rstrip(".")
            trouvailles.append((m.start(), re.sub(r"^https?://", "", url).split("/")[0], url))
        for _, titre, url in sorted(trouvailles):
            if url not in vues:
                vues.add(url)
                liens.append((titre, url))
    return liens


def _hote(url: str) -> str:
    return re.sub(r"^https?://", "", url).split("/")[0].lower().removeprefix("www.")


def _mots_sans_accents(texte: str) -> set[str]:
    import unicodedata

    plat = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    return {mot for mot in re.findall(r"[a-z0-9]{3,}", plat)}


_DOMAINE_EN_CLAIR_RE = re.compile(
    rf"(?<![\w./\[(-])(?:www\.)?(?P<hote>(?:[a-z0-9-]+\.)+{_TLD})(?![\w-]|\.[a-z]|/|\]\()", re.IGNORECASE
)


def _domaines_en_liens(ligne: str, liens: list[tuple[str, str]]) -> str:
    """Sixième vague (Karim, Mistral, 08/12) : « … (ADEME) — agirpourlatransition.ademe.fr »
    citait sa source sans lien, et le moteur ajoutait une diapositive Sources de
    plus. Un domaine écrit en clair devient un lien vers la page montrée de ce
    site ; s'il y en a plusieurs, celle dont l'adresse partage le plus de mots
    avec la ligne, et seulement si elle est la seule dans ce cas. Aucune adresse
    inventée : un domaine sans page montrée reste du texte."""
    if "://" in ligne and not _LIEN_MARKDOWN_RE.search(ligne):
        return ligne
    hors_liens = _LIEN_MARKDOWN_RE.sub(lambda m: "\x01" * len(m.group(0)), ligne)
    morceaux, debut = [], 0
    for trouve in _DOMAINE_EN_CLAIR_RE.finditer(hors_liens):
        hote = trouve.group("hote").lower().removeprefix("www.")
        candidats = [url for _, url in liens if _hote(url) == hote]
        if len(candidats) > 1:
            mots = _mots_sans_accents(ligne)
            scores = [len(mots & _mots_sans_accents(url.split("/", 3)[-1])) for url in candidats]
            meilleur = max(scores)
            candidats = [url for url, score in zip(candidats, scores, strict=True) if score == meilleur]
            if meilleur == 0:
                candidats = []
        if len(candidats) != 1:
            continue
        morceaux.append(ligne[debut:trouve.start()])
        morceaux.append(f"[{trouve.group(0)}]({candidats[0]})")
        debut = trouve.end()
    return "".join(morceaux) + ligne[debut:] if morceaux else ligne


def _sources_deja_sur_les_diapositives(lignes: list[str], liens: list[tuple[str, str]]) -> bool:
    """Le plan cite-t-il déjà ses sources, cliquables, sur les diapositives ?
    Au moins une adresse dans le corps, et chaque page montrée que le corps
    cite (par son adresse ou par son site) y est un lien."""
    corps = "\n".join(lignes)
    if not re.search(r"https?://", corps):
        return False
    adresses_liees = {url.rstrip(".") for url in (*(u for _, u in _LIEN_MARKDOWN_RE.findall(corps)),
                                                    *_URL_NUE_RE.findall(corps))}
    hors_liens = _URL_NUE_RE.sub(" ", _LIEN_MARKDOWN_RE.sub(" ", corps))
    for _, url in liens:
        if url in adresses_liees:
            continue
        if any(m.group("hote").lower().removeprefix("www.") == _hote(url)
               for m in _DOMAINE_EN_CLAIR_RE.finditer(hors_liens)):
            return False
    return True


_SOURCES_EN_FIN_RE = re.compile(
    r"\b(?:sources?|liens)\b[^\n]{0,120}?\b(?:en|à la) fin (?:de|du) (?:la |du )?"
    r"(?:deck|présentation|document|diaporama|support|fichier)",
    re.IGNORECASE,
)


def _sources_annoncees_ou_ecrites(contenu: str, textes_vus: list[str]) -> bool:
    """La diapositive Sources est demandée par le plan : une ligne « Sources : »
    écrite dans le plan (lot ppt, cas des vaches au Brésil), ou des sources
    annoncées « en fin de deck » par le modèle (Karim, Mistral, quatrième
    vague). Elle reste ajoutée, même si le plan cite aussi des liens."""
    if any(_LIGNE_SOURCES_RE.match(ligne) for ligne in contenu.split("\n")):
        return True
    return any(_SOURCES_EN_FIN_RE.search(texte or "") for texte in (contenu, *textes_vus))


def _avec_sources_vues(contenu: str, textes_vus: list[str]) -> str:
    """Relance 0.91 (cas des vaches au Brésil) : un PowerPoint issu d'une
    recherche finit par une diapositive « Sources » qui reprend les liens
    montrés dans la conversation. Aucun lien vu : aucune diapositive.
    La ligne « Sources : ... » du plan ne reste pas en puce d'une autre
    diapositive."""
    sources = _sources_vues(textes_vus)
    if not sources:
        return contenu
    # 0.91 (personas du 07/12) : la diapositive « Sources » écrite par le
    # modèle (« site, titre », sans adresse) était gardée telle quelle ; elle
    # cède la place aux liens vus, dans l'ordre où ils ont été montrés.
    lignes, gardees, dans_sources, titre_sources = [], [], False, "Sources"
    for ligne in contenu.rstrip().split("\n"):
        titre_lu = _titre_de_diapositive(ligne.strip())
        if titre_lu is not None:
            dans_sources = bool(_TITRE_SOURCES_RE.match(titre_lu))
            if dans_sources:
                # Elle reste à sa place dans le plan (« 7. Sources » avant « 8. »).
                if titre_sources == "Sources" and _MARQUE_SOURCES not in lignes:
                    lignes.append(_MARQUE_SOURCES)
                titre_sources = titre_lu
                continue
        if dans_sources:
            # Une note de la diapositive (« points de vigilance ») reste.
            if ligne.strip() and not re.fullmatch(r"\s*-{3,}\s*", ligne) and not _ENTREE_DE_SOURCE_RE.search(ligne):
                gardees.append(ligne.strip() if ligne.lstrip().startswith(("- ", "* ")) else f"- {ligne.strip()}")
        elif not _LIGNE_SOURCES_RE.match(ligne):
            lignes.append(ligne)
    if _MARQUE_SOURCES not in lignes and not _sources_annoncees_ou_ecrites(contenu, textes_vus):
        # Sixième vague (Karim, Mistral, 08/12) : 9 pour 8, la neuvième étant
        # la diapositive Sources ajoutée ici alors que le modèle avait mis ses
        # liens sur chaque diapositive. Sans diapositive Sources dans le plan,
        # le moteur n'en ajoute plus quand le plan cite déjà ses sources,
        # cliquables, là où il s'en sert ; un site cité en clair devient un
        # lien vers la page montrée. Sans aucune adresse dans le plan (cas des
        # vaches au Brésil), la diapositive des liens vus reste ajoutée, de
        # même quand elle est écrite ou annoncée (`_sources_annoncees_ou_ecrites`).
        liens = _liens_vus(textes_vus)
        couverture_passee, avec_liens = 0, []
        for ligne in contenu.rstrip().split("\n"):
            if ligne.lstrip().startswith("#") or re.fullmatch(r"\s*-{3,}\s*", ligne):
                couverture_passee += 1
            avec_liens.append(_domaines_en_liens(ligne, liens) if couverture_passee >= 2 else ligne)
        if _sources_deja_sur_les_diapositives(avec_liens, liens):
            return "\n".join(avec_liens)
    while lignes and (not lignes[-1].strip() or re.fullmatch(r"\s*-{3,}\s*", lignes[-1])):
        lignes.pop()
    puces = "\n".join([*(f"- {source}" for source in sources), *gardees])
    diapositive = f"## {titre_sources}\n{puces}\n"
    if _MARQUE_SOURCES in lignes:
        return "\n".join(lignes).replace(_MARQUE_SOURCES, diapositive.rstrip())
    return "\n".join(lignes).rstrip() + f"\n\n---\n\n{diapositive}"
