"""Champs non remplis dans un texte destiné à un tiers."""

import re
from typing import Any

from .html_sanitizer import texte_du_mail
from .memory_cards import normaliser

_CROCHETS = re.compile(r"\[([^\[\]]*)\]")
_INSTRUCTION = re.compile(
    r"\b(?:a (?:completer|preciser|indiquer|renseigner|inserer|confirmer|definir|remplir|ajouter|fixer|fournir)"
    r"|(?:inser|indiqu|precis|renseign|complet)(?:er|ez)\b|manquant(?:e)?|non (?:renseigne|communique)e?)\b"
)
_CHAMP = re.compile(
    r"(?:(?:votre|ton|mon|son|le|la) )?(?:(?:numero de )?tel(?:ephone)?|portable|prenom|nom|adresse"
    r"|e?mail|courriel|coordonnees|signature|societe|entreprise|date|lieu|ville|montant|prix|heure|unite)"
    r"(?: (?:et )?(?:le )?(?:nom|prenom))?(?: (?:du|de la|de l['’]|de) .+)?"
)


def blanc(texte: str) -> bool:
    # Un objet [Urgent], un numéro [42] ou un renvoi [1] ne sont pas des champs.
    for occurrence in _CROCHETS.finditer(texte):
        valeur = " ".join(normaliser(occurrence[1]).split()).strip(" .…_*-")
        if not valeur or _INSTRUCTION.search(valeur) or _CHAMP.fullmatch(valeur):
            return True
    return False


def mail_incomplet(mail: dict[str, Any]) -> bool:
    corps = str(mail.get("body") or "")
    return blanc(str(mail.get("subject") or "")) or blanc(texte_du_mail(corps) if mail.get("is_html") else corps)


REPRENDRE = (
    "Le mail contient encore un blanc entre crochets. Reprends send_email avec un texte complet, sans inventer "
    "d’information. Omets la mention facultative en entier ou demande la précision dans ta réponse."
)
REFUS = "Il reste un blanc entre crochets dans le mail. Vérifie les informations manquantes. Aucun mail envoyé."


DOCUMENT = (
    "Le document contient un champ à compléter. Reprends generate_document avec les mots de la personne "
    "sans rien inventer. Si une information est indispensable, demande-la dans la conversation. "
    "Pour un formulaire à remplir, utilise des pointillés ou des cases vides."
)
_SUFFIXE = re.compile(
    r"(?P<expression>\b[^\W\d_]+[ \t]+(?P<nombre>\d{1,6}))(?:\*\*|__)?"
    r"(?P<fin>[ \t]*:?[ \t]*(?P<champ>\[[^\[\]\n]+\]))(?=[ \t]*[.!?]?[ \t]*$)", re.MULTILINE
)


def _mots_suffisants(texte: str, demande: str) -> str:
    """Ne retirer qu’une annotation en fin de ligne après une quantité déjà dite telle quelle."""
    from .tarifs import _en_lettres

    dits = " ".join(normaliser(demande).replace("-", " ").split())

    def reprendre(m: re.Match[str]) -> str:
        if not _INSTRUCTION.search(normaliser(m["champ"])):
            return m[0]
        expression = normaliser(m["expression"]).split()
        nombre = int(m["nombre"])
        formes = [m["nombre"]]
        if nombre < 100:
            formes.append(normaliser(_en_lettres(nombre)))
        if any(re.search(rf"\b{re.escape(expression[0])} {forme}\b(?![,.]\d)", dits) for forme in formes):
            return m[0][:-len(m["fin"])]
        return m[0]

    return _SUFFIXE.sub(reprendre, texte)


def document_incomplet(arguments: dict[str, Any], demande: str) -> bool:
    """Préserver les blancs d’un modèle à remplir et les citations fournies."""
    fmt = str(arguments.get("format") or "").strip().lower()
    if fmt not in ("pptx", "docx", "pdf", "xlsx") or arguments.get("reprise") == "vider":
        return False
    for cle in ("title", "content"):
        texte = arguments.get(cle)
        if not isinstance(texte, str) or "[" not in texte:
            continue
        if fmt == "pptx":
            texte = arguments[cle] = _mots_suffisants(texte, demande)
        for occurrence in _CROCHETS.finditer(texte):
            if occurrence[0] in demande:
                continue
            if _INSTRUCTION.search(normaliser(occurrence[1])) or (fmt == "pptx" and blanc(occurrence[0])):
                return True
    return False
