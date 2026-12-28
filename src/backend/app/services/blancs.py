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
