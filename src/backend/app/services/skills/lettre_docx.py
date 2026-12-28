"""Une lettre a la forme d'une lettre (0.93).

« J'ai besoin d'un courrier à mon propriétaire » sortait comme un rapport :
grand titre bleu, adresses empilées avec les paragraphes, signature seule en
page 2. Quand le contenu est une lettre (objet, appel, formule de politesse),
il prend la disposition française : expéditeur à gauche, destinataire et date
à droite, objet en gras, signature à droite.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from app.services.skills.marques_document import SEPARATEUR
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt, RGBColor

from .markdown_docx import _add_formatted_text, nettoyer_controles_xml

_OBJET_RE = re.compile(r"^\W{0,4}(?:objet|réf(?:érence)?s?|p\.?j\.?|pièces? jointes?)\W{0,4}:", re.IGNORECASE)
_APPEL_RE = re.compile(
    r"^\W{0,3}(?:madame|monsieur|mesdames|messieurs|bonjour|chers?|chère?s?|maître|docteur)\b[^.;:!?]{0,60},\W{0,3}$",
    re.IGNORECASE,
)
_POLITESSE_RE = re.compile(
    r"\b(?:salutations|sentiments (?:distingués|les meilleurs|respectueux)|cordialement|bien à vous|"
    r"considération distinguée|je vous prie (?:d'|d’)agréer|veuillez (?:agréer|recevoir|croire))\b",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"^\W{0,3}(?:(?:fait )?(?:à\s+)?[\w' ’\-\[\]().]{2,45},?\s+)?le\s+(?:\[.*\]|\d{1,2}(?:er)?\s+\S+\s+\d{4}|\d{1,2}/\d{1,2}/\d{2,4})\W{0,3}$"
    r"|^\W{0,3}\[(?:ville|lieu)[^\]]*\]\s*,?\s*le\b.*$",
    re.IGNORECASE,
)
_DESTINATAIRE_RE = re.compile(
    r"^\W{0,3}(?:à l['’]attention d|à\s+(?:\[|m\.|mme|monsieur|madame|maître|la |l['’]|sci|sarl|sas)|destinataire\b|"
    r"(?:monsieur|madame|m\.|mme|maître|sci|sarl|société|cabinet)\s+\S|"
    r"\[[^\]]*(?:destinataire|propriétaire|bailleur|client|fournisseur|syndic|mairie|organisme|société|assur)[^\]]*\])",
    re.IGNORECASE,
)


def est_une_lettre(contenu: str) -> bool:
    lignes = [ligne.strip() for ligne in contenu.split("\n") if ligne.strip()]
    if not 5 <= len(lignes) <= 80 or sum(ligne.startswith("## ") for ligne in lignes) > 1 or "|" in contenu and "---|" in contenu:
        return False
    appel = next((i for i, ligne in enumerate(lignes) if _APPEL_RE.match(ligne)), None)
    if appel is None or appel > 25:
        return False
    objet = any(_OBJET_RE.match(ligne) for ligne in lignes[:appel + 3])
    return objet and any(_POLITESSE_RE.search(ligne) for ligne in lignes[appel:])


def _sans_marques_de_titre(ligne: str) -> str:
    return re.sub(r"\s{2,}$", "", re.sub(r"^#{1,6}\s+", "", ligne)).strip()


@dataclass
class Lettre:
    """Les blocs d'une lettre, pour le Word comme pour le PDF."""

    expediteur: list[str]
    destinataire: list[str]
    dates: list[str]
    objets: list[str]
    corps: list[str]
    #: Rang, dans le corps, de la formule de politesse : la signature vient après.
    politesse: int


def lire_la_lettre(contenu: str) -> Lettre:
    """Tout le texte y est, sauf le titre du document placé en tête par le modèle : l'objet le dit déjà."""
    brutes = [ligne.strip() for ligne in nettoyer_controles_xml(contenu).split("\n")]
    while brutes and (not brutes[0] or brutes[0].startswith("# ")):
        brutes.pop(0)
    lignes = [ligne for ligne in brutes if not re.fullmatch(SEPARATEUR, ligne)]
    appel = next(i for i, ligne in enumerate(lignes) if _APPEL_RE.match(_sans_marques_de_titre(ligne)))
    en_tete = lignes[:appel]
    # Le bloc d'en-tête : expéditeur, destinataire, date, objet.
    blocs: list[list[str]] = [[]]
    for ligne in en_tete:
        if ligne:
            blocs[-1].append(_sans_marques_de_titre(ligne))
        elif blocs[-1]:
            blocs.append([])
    a_plat = [(ligne, rang) for rang, bloc in enumerate(blocs) for ligne in bloc]
    explicite = next((i for i, (ligne, _) in enumerate(a_plat) if i and _DESTINATAIRE_RE.match(ligne)
                      and not _DATE_RE.match(ligne) and not _OBJET_RE.match(ligne)), None)
    if explicite is not None and (rang := a_plat[explicite][1]) > 0:
        # « Mairie de Forcalquier », écrit juste au-dessus de « À l'attention de », est au destinataire.
        explicite = next(i for i, (_, r) in enumerate(a_plat) if r == rang)
    # Sans destinataire nommé, le second bloc qui n'est ni date ni objet l'est.
    blocs_d_adresse = [r for r, bloc in enumerate(blocs) if bloc and not _DATE_RE.match(bloc[0]) and not _OBJET_RE.match(bloc[0])]
    premier_du_second = (next((i for i, (_, r) in enumerate(a_plat) if r == blocs_d_adresse[1]), None)
                         if len(blocs_d_adresse) >= 2 and all(len(blocs[r]) >= 2 for r in blocs_d_adresse[:2]) else None)
    debut_destinataire = explicite if explicite is not None else premier_du_second

    expediteur, destinataire, dates, objets = [], [], [], []
    for i, (ligne, _) in enumerate(a_plat):
        if _OBJET_RE.match(ligne):
            objets.append(ligne)
        elif _DATE_RE.match(ligne):
            dates.append(ligne)
        elif debut_destinataire is not None and i >= debut_destinataire:
            destinataire.append(ligne)
        else:
            expediteur.append(ligne)
    corps = [_sans_marques_de_titre(ligne) for ligne in lignes[appel:] if ligne]
    politesse = max((i for i, ligne in enumerate(corps) if _POLITESSE_RE.search(ligne)), default=len(corps) - 1)
    return Lettre(expediteur, destinataire, dates, objets, corps, politesse)


def rendre_la_lettre(doc: Any, contenu: str, *, accent: str | None = None) -> None:
    """Écrit la lettre dans le document. Une lettre n'a pas de titre : la couleur
    demandée va au nom de l'expéditeur et à l'objet."""
    lettre = lire_la_lettre(contenu)
    expediteur, objets, corps, politesse = lettre.expediteur, lettre.objets, lettre.corps, lettre.politesse

    def bloc_serre(textes: list[str], *, droite: bool = False, avant: float = 0, apres: float = 0) -> None:
        for rang, texte in enumerate(textes):
            para = doc.add_paragraph()
            _add_formatted_text(para, texte)
            mise = para.paragraph_format
            mise.space_before = Pt(avant if rang == 0 else 0)
            mise.space_after = Pt(apres if rang == len(textes) - 1 else 0)
            mise.line_spacing = 1.1
            if droite:
                mise.left_indent = Cm(9)

    def colorer(run: Any) -> None:
        run.bold = True
        if accent:
            run.font.color.rgb = RGBColor.from_string(accent)

    bloc_serre(expediteur)
    if accent and expediteur:
        for run in doc.paragraphs[-len(expediteur)].runs:
            colorer(run)
    bloc_serre(lettre.destinataire, droite=True, avant=14)
    bloc_serre(lettre.dates, droite=True, avant=14)
    for rang, objet in enumerate(objets):
        para = doc.add_paragraph()
        _add_formatted_text(para, objet if "**" in objet else re.sub(r"^([^:]+:)", r"**\1**", objet))
        if accent and para.runs:
            colorer(para.runs[0])
        para.paragraph_format.space_before = Pt(18 if rang == 0 else 0)
        para.paragraph_format.space_after = Pt(14 if rang == len(objets) - 1 else 2)

    for i, texte in enumerate(corps):
        signature = i > politesse
        puce = re.match(r"^[-*]\s+(.*)$", texte)
        para = doc.add_paragraph(style="List Bullet") if puce and not signature else doc.add_paragraph()
        _add_formatted_text(para, puce.group(1) if puce else texte)
        mise = para.paragraph_format
        mise.space_after = Pt(3 if puce else 9)
        if not puce and not signature:
            para.alignment = WD_ALIGN_PARAGRAPH.LEFT
        if signature:
            # La signature ne passe jamais seule à la page suivante.
            mise.left_indent = Cm(9)
            # La place d'une signature à la main.
            mise.space_before = Pt(48 if i == politesse + 1 else 0)
            mise.space_after = Pt(0)
        mise.keep_with_next = politesse - 1 <= i < len(corps) - 1
