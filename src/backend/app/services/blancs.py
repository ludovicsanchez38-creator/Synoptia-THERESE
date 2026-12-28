"""Champs non remplis dans un texte destiné à un tiers."""

import re
from collections.abc import Iterable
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


#: Les crochets de l'objet repris d'un mail reçu ou de la demande, gardés avec la carte pour être relus de même au clic.
REPRIS = "_crochets_repris"


def _dits(occurrence: re.Match[str]) -> str:
    return " ".join(normaliser(occurrence[1]).split())


def _pas_un_champ(occurrence: re.Match[str], valeur: str) -> bool:
    """« [ ] oui », « le carrelage […] est fendu » et « [Prix : 45 €] » n'attendent rien de la personne."""
    avant = occurrence.string[:occurrence.start()]
    if valeur:
        return bool(re.search(r"\d|:\s*\S", valeur)) and not _INSTRUCTION.search(valeur)
    if "." in _dits(occurrence):
        return avant.count("«") > avant.count("»")
    return re.search(r"(?:^|\n)[\s*•-]*$", avant) is not None


def blanc(texte: str, sources: Iterable[str] = ()) -> bool:
    """Un champ que personne n'a rempli. Un crochet déjà écrit dans une source n'en est pas un."""
    connus = {_dits(o) for source in sources for o in _CROCHETS.finditer(source)}
    # Un objet [Urgent], un numéro [42] ou un renvoi [1] ne sont pas des champs.
    for occurrence in _CROCHETS.finditer(texte):
        valeur = _dits(occurrence).strip(" .…_*-:")
        if _dits(occurrence) in connus or _pas_un_champ(occurrence, valeur):
            continue
        if not valeur or _INSTRUCTION.search(valeur) or _CHAMP.fullmatch(valeur):
            return True
    return False


def _visible(mail: dict[str, Any]) -> tuple[str, str]:
    corps = str(mail.get("body") or "")
    return str(mail.get("subject") or ""), texte_du_mail(corps) if mail.get("is_html") else corps


def mail_incomplet(mail: dict[str, Any], objets: Iterable[str] = ()) -> bool:
    """`objets` ne vaut que pour l'objet, que la réponse reprend tel quel. Dans le texte, « Bonjour [Prénom] »
    reste un blanc même quand la personne ou un modèle de mail l'a écrit : c'était à remplir."""
    objet, corps = _visible(mail)
    return blanc(objet, [*objets, *(mail.get(REPRIS) or ())]) or blanc(corps)


def crochets_repris(mail: dict[str, Any], objets: Iterable[str]) -> list[str]:
    connus = {_dits(o) for objet in objets for o in _CROCHETS.finditer(objet)}
    return sorted({f"[{_dits(o)}]" for o in _CROCHETS.finditer(_visible(mail)[0]) if _dits(o) in connus})


REPRENDRE = (
    "Le mail contient encore un blanc entre crochets. Reprends send_email avec un texte complet, sans inventer "
    "d’information. Omets la mention facultative en entier ou demande la précision dans ta réponse."
)
REFUS = "Il reste un blanc entre crochets dans le mail. Vérifie les informations manquantes. Aucun mail envoyé."


def reponse_apres_refus(texte: str) -> str:
    """Le modèle demande ce qui manque, comme sa consigne le dit : sa question se lit. Une annonce, elle, serait fausse."""
    return f"{texte.rstrip()}\n\nAucun mail n’est préparé pour l’instant." if "?" in texte else REFUS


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
